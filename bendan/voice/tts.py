"""語音合成（TTS）：後端產出音檔交給瀏覽器 `<audio>` 播放，讓 Chrome WebRTC AEC 直接消除笨笨的回音。

為什麼不用瀏覽器內建的 `window.speechSynthesis`？
- `speechSynthesis` 走作業系統語音引擎（Windows SAPI／macOS AVSpeechSynthesizer），繞過瀏覽器的混音器，
  導致 `getUserMedia({ echoCancellation: true })` 抓不到參考音軌，麥克風會把笨笨的聲音當成主人指令。
- 改由後端合成 MP3／WAV 透過 HTML5 `<audio>` 播放，瀏覽器原生 AEC 可以直接消掉笨笨的聲音，
  再搭配文字層回音過濾（`is_echo_transcript`）當第二道防線，讓玩家在笨笨講話時也能隨時語音插嘴。

後端優先順序（`connect_tts("auto")`）：
1. `BENDAN_TTS_URL`：自架 OpenAI 相容 `/v1/audio/speech`（例如本機 Kokoro／Piper 伺服器，延遲最低）
2. `edge-tts`：微軟神經網路台灣國語女聲（`zh-TW-HsiaoChenNeural`），使用共用的背景 event loop 與
   `aiohttp.TCPConnector` 連線池降低延遲，並加上 LRU 快取讓常見台詞 0 ms 播放
3. 都沒有時安靜回傳 `None`，前端自動退回瀏覽器 `speechSynthesis`（沒有波形，回音模型改用 flat 估計）
"""
import asyncio
import base64
import os
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass

from .audio import make_wav

DEFAULT_VOICE = "zh-TW-HsiaoChenNeural"

# 對應前端 EMO_VOICE 的情緒語調（語速 rate、音高 pitch）
EMO_PROSODY = {
    "普通": ("+12%", "+8Hz"),
    "得意": ("+18%", "+16Hz"),
    "委屈": ("-4%", "-8Hz"),
    "生氣": ("+22%", "+12Hz"),
    "慌張": ("+28%", "+20Hz"),
    "呆住": ("-10%", "-4Hz"),
}

# 常見即時回覆：啟動時可背景預熱進快取，觸發時 0 ms 播放
PREWARM_PHRASES = (
    ("收到！緊急煞車！", "普通"),
    ("好啦，回家充電。", "普通"),
)

_STAGE_DIR_RE = re.compile(r"[（(][^）)]*[）)]")
_EMOJI_RE = re.compile(r"[\U0001F000-\U0001FAFF\u2190-\u2BFF\uFE0F\u200D]")
_KEEP_CHAR_RE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]+")
_STOP_URGENT_RE = re.compile(r"^(停|停止|停下|停下來|煞車|別動|stop)$", re.I)


def clean_tts_text(text):
    """去掉括號裡的動作旁白和 emoji，跟前端 speakLine() 一致。"""
    s = _STAGE_DIR_RE.sub("", str(text or ""))
    s = _EMOJI_RE.sub("", s)
    return " ".join(s.split()).strip()


def _norm_chars(text):
    return "".join(_KEEP_CHAR_RE.findall(clean_tts_text(text).lower()))


def is_echo_transcript(heard, spoken):
    """判斷語音辨識結果 `heard` 是否為笨笨正在講的台詞 `spoken` 漏進麥克風的殘餘回音。

    - 緊急煞車指令（「停」「煞車」「別動」等）除非笨笨剛好只唸那幾個字，否則絕不擋掉。
    - 其餘情況：若 `heard` 是 `spoken` 的子字串，或跟 `spoken` 的最長共同子序列（要照順序）佔 `heard` 的 70% 以上，
      判定為殘餘回音（辨識錯幾個同音字也擋得住）。只是有幾個字一樣（「去客廳掃地」vs「我去廚房掃地」）不算。
    """
    h = _norm_chars(heard)
    if not h:
        return True
    s = _norm_chars(spoken)
    if not s:
        return False
    if _STOP_URGENT_RE.fullmatch(h) and h != s:
        return False
    if len(h) >= 2 and h in s:
        return True
    return len(h) >= 2 and _lcs_len(h, s) / len(h) >= 0.70


def _lcs_len(a, b):
    """最長共同子序列長度（短字串用，O(len(a)·len(b))）。"""
    prev = [0] * (len(b) + 1)
    for ca in a:
        cur = [0]
        for j, cb in enumerate(b, 1):
            cur.append(prev[j - 1] + 1 if ca == cb else max(prev[j], cur[j - 1]))
        prev = cur
    return prev[-1]


@dataclass
class TTSResult:
    audio_b64: str = ""
    mime: str = "audio/mpeg"
    text: str = ""
    latency_ms: float = 0.0
    cached: bool = False
    backend: str = ""
    error: str = ""


class _TTSBackend:
    name = "base"
    label = "TTS"
    voice = ""

    def run(self, text, emotion="普通"):
        """回傳 (audio_bytes, mime_type)。"""
        raise NotImplementedError


class EdgeTTSBackend(_TTSBackend):
    """Microsoft Edge Neural TTS（台灣國語 `zh-TW-HsiaoChenNeural`），背景共用事件迴圈與連線池。"""

    name = "edge"

    def __init__(self, voice=None, connect_timeout=5, receive_timeout=10):
        import aiohttp  # noqa: F401
        import edge_tts  # noqa: F401
        self.voice = voice or os.getenv("BENDAN_TTS_VOICE") or DEFAULT_VOICE
        self.connect_timeout = connect_timeout
        self.receive_timeout = receive_timeout
        self.label = f"Edge TTS（{self.voice}）"
        self._loop = None
        self._thread = None
        self._connector = None
        self._init_lock = threading.Lock()

    def _ensure_loop(self):
        with self._init_lock:
            if self._loop is not None and self._loop.is_running():
                return self._loop
            loop = asyncio.new_event_loop()
            ready = threading.Event()

            def _runner():
                asyncio.set_event_loop(loop)
                ready.set()
                loop.run_forever()

            t = threading.Thread(target=_runner, name="bendan-tts-loop", daemon=True)
            t.start()
            ready.wait(2.0)
            self._loop = loop
            self._thread = t
            return loop

    async def _synth_async(self, text, rate, pitch):
        import aiohttp
        import edge_tts
        if self._connector is None or self._connector.closed:
            self._connector = aiohttp.TCPConnector(limit=4, ttl_dns_cache=300)
        comm = edge_tts.Communicate(
            text,
            voice=self.voice,
            rate=rate,
            pitch=pitch,
            boundary="SentenceBoundary",
            connector=self._connector,
            connect_timeout=self.connect_timeout,
            receive_timeout=self.receive_timeout,
            max_retries=1,
        )
        buf = bytearray()
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                buf.extend(chunk["data"])
        return bytes(buf), "audio/mpeg"

    def run(self, text, emotion="普通"):
        rate, pitch = EMO_PROSODY.get(emotion, EMO_PROSODY["普通"])
        loop = self._ensure_loop()
        fut = asyncio.run_coroutine_threadsafe(self._synth_async(text, rate, pitch), loop)
        return fut.result(timeout=self.receive_timeout + 2)


class OpenAITTSBackend(_TTSBackend):
    """OpenAI 相容 `/v1/audio/speech`（例如本機 Kokoro-FastAPI、Piper HTTP 伺服器）。"""

    name = "openai"

    def __init__(self, base_url, api_key="none", model="tts-1", voice="alloy", timeout=10.0):
        from openai import OpenAI
        self.client = OpenAI(base_url=base_url, api_key=api_key or "none", timeout=timeout)
        self.model = model
        self.voice = voice
        self.label = f"TTS API（{model}/{voice}）"

    def run(self, text, emotion="普通"):
        resp = self.client.audio.speech.create(model=self.model, voice=self.voice, input=text, response_format="mp3")
        return resp.read(), "audio/mpeg"


class FakeTTSBackend(_TTSBackend):
    """離線測試用假後端：快速回傳一小段合法 WAV，不連網。"""

    name = "fake"

    def __init__(self, latency_ms=0.0, fail=False):
        self.voice = "fake-zh-TW"
        self.label = "離線測試 TTS"
        self.latency_ms = latency_ms
        self.fail = fail
        self.calls = []
        self._wav = make_wav([0.0] * 160, 16000)

    def run(self, text, emotion="普通"):
        self.calls.append((text, emotion))
        if self.latency_ms > 0:
            time.sleep(self.latency_ms / 1000.0)
        if self.fail:
            raise RuntimeError("fake tts failure")
        return self._wav, "audio/wav"


class TTSState:
    def __init__(self, cache_size=128):
        self.backend = None
        self.cache = OrderedDict()
        self.cache_size = cache_size
        self.lock = threading.Lock()

    def get_cached(self, key):
        with self.lock:
            val = self.cache.get(key)
            if val is not None:
                self.cache.move_to_end(key)
            return val

    def put_cached(self, key, value):
        with self.lock:
            self.cache[key] = value
            self.cache.move_to_end(key)
            while len(self.cache) > self.cache_size:
                self.cache.popitem(last=False)

    def clear_cache(self):
        with self.lock:
            self.cache.clear()


TTS_STATE = TTSState()


def tts_label():
    return TTS_STATE.backend.label if TTS_STATE.backend else ""


def connect_tts(backend="auto", voice=None, verbose=False):
    """設定音檔 TTS 後端；回傳後端物件，或 None（退回瀏覽器 speechSynthesis）。"""
    if isinstance(backend, _TTSBackend):
        TTS_STATE.backend = backend
        return backend
    if backend in (None, False, "off", "browser"):
        TTS_STATE.backend = None
        return None

    choice = os.getenv("BENDAN_TTS", "auto").strip().lower() if backend == "auto" else str(backend).strip().lower()
    if choice in ("off", "none", "false", "0", "browser"):
        TTS_STATE.backend = None
        return None

    def try_api():
        url = os.getenv("BENDAN_TTS_URL")
        if not url:
            return None
        return OpenAITTSBackend(
            url,
            os.getenv("BENDAN_TTS_KEY", "none"),
            os.getenv("BENDAN_TTS_MODEL", "tts-1"),
            voice or os.getenv("BENDAN_TTS_VOICE", "alloy"),
        )

    def try_edge():
        return EdgeTTSBackend(voice=voice)

    order = {"auto": [try_api, try_edge], "api": [try_api], "edge": [try_edge]}.get(choice)
    if order is None:
        raise ValueError(f"未知的 TTS 後端：{backend!r}（可用：auto / edge / api / off）")

    be, last_err = None, None
    for fn in order:
        try:
            be = fn()
            if be is not None:
                break
        except Exception as exc:   # noqa: BLE001
            last_err = exc

    TTS_STATE.backend = be
    if verbose:
        if be is not None:
            print(f"🔊 音檔 TTS 就緒：{be.label}（支援瀏覽器 AEC 回音消除與語音插話）")
        else:
            print(f"⚠️ 找不到音檔 TTS 後端（{last_err or '未安裝 edge-tts'}），將使用瀏覽器內建語音。")
    return be


def synthesize(text, emotion="普通", backend=None):
    """把文字合成為 base64 音檔（帶 LRU 快取與安全錯誤處理，絕不拋出未捕捉例外）。"""
    clean = clean_tts_text(text)
    res = TTSResult(text=clean)
    if not clean:
        return res
    be = backend or TTS_STATE.backend
    if be is None:
        res.error = "未設定 TTS 後端"
        return res
    res.backend = be.name

    cache_key = (be.name, getattr(be, "voice", ""), emotion, clean)
    hit = TTS_STATE.get_cached(cache_key)
    if hit is not None:
        res.audio_b64, res.mime = hit
        res.cached = True
        res.latency_ms = 0.0
        return res

    t0 = time.perf_counter()
    try:
        raw, mime = be.run(clean, emotion)
        if not raw:
            res.error = "TTS 回傳空音檔"
            return res
        b64 = base64.b64encode(raw).decode("ascii")
        TTS_STATE.put_cached(cache_key, (b64, mime))
        res.audio_b64 = b64
        res.mime = mime
        res.latency_ms = (time.perf_counter() - t0) * 1000.0
    except Exception as exc:   # noqa: BLE001
        res.latency_ms = (time.perf_counter() - t0) * 1000.0
        res.error = f"{type(exc).__name__}: {str(exc)[:100]}"
    return res


def prewarm(phrases=PREWARM_PHRASES, backend=None):
    """在背景執行緒預熱常見短句，讓緊急煞車／回充等回覆 0 ms 播放。"""
    be = backend or TTS_STATE.backend
    if be is None:
        return

    def _job():
        for text, emo in phrases:
            synthesize(text, emotion=emo, backend=be)

    threading.Thread(target=_job, name="bendan-tts-prewarm", daemon=True).start()


def benchmark_tts(phrases=None, backend=None):
    """實測 TTS 合成延遲（冷啟動、連續請求、快取命中），回傳每筆量測結果。"""
    be = backend or TTS_STATE.backend or connect_tts("auto", verbose=False)
    if be is None:
        raise RuntimeError("找不到可用的 TTS 後端（請安裝 edge-tts 或設定 BENDAN_TTS_URL）")
    samples = phrases or [
        ("短句(4字)", "收到煞車", "普通"),
        ("中句(12字)", "好啦好啦，往前走三格吸乾淨！", "得意"),
        ("長句(26字)", "哎呀好痛喔！這面牆怎麼這麼硬啦，我差點把殼都撞歪了！", "委屈"),
        ("再測中句(10字)", "轉彎囉，準備進廚房吸灰塵！", "普通"),
        ("快取命中(12字)", "好啦好啦，往前走三格吸乾淨！", "得意"),
    ]
    TTS_STATE.clear_cache()
    rows = []
    for label, text, emo in samples:
        r = synthesize(text, emotion=emo, backend=be)
        rows.append({
            "label": label,
            "chars": len(r.text),
            "latency_ms": round(r.latency_ms, 1),
            "cached": r.cached,
            "bytes": len(base64.b64decode(r.audio_b64)) if r.audio_b64 else 0,
            "backend": r.backend,
            "error": r.error,
        })
    return rows
