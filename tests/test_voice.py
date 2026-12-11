"""語音輸入：WAV 解碼與音量、辨識結果清理、後端選擇、遊戲視窗的語音流程（全部離線，用 FakeBackend）。"""
import base64
import json
import math
import time

import pytest
from conftest import drive

from bendan import voice
from bendan.voice import FakeBackend, clean_transcript, decode_wav, make_wav, transcribe


def tone(seconds=1.0, amp=0.1, rate=16000, freq=220):
    return make_wav([amp * math.sin(2 * math.pi * freq * i / rate) for i in range(int(seconds * rate))], rate)


def test_decode_wav_measures_length_and_loudness():
    clip = decode_wav(tone(1.0, 0.1))
    assert clip.rate == 16000 and abs(clip.seconds - 1.0) < 1e-6
    assert -26 < clip.rms_dbfs < -21 and not clip.shout and not clip.silent
    assert decode_wav(tone(1.0, 0.9)).shout                     # 很大聲＝大吼
    assert decode_wav(tone(1.0, 0.001)).silent                  # 幾乎沒聲音
    assert decode_wav(base64.b64encode(tone(0.2)).decode()).too_short   # 也吃 base64


def test_resample_to_16k():
    np = pytest.importorskip("numpy")
    x = decode_wav(tone(0.5, 0.1, rate=48000)).to_float32()
    assert isinstance(x, np.ndarray) and len(x) == 8000


@pytest.mark.parametrize("raw, expected", [
    ("请往前走三格然后吸", "請往前走三格然後吸"),               # 簡轉繁
    ("做轉兩次 然後西", "左轉兩次然後吸"),                      # 同音字＋多餘空白
    ("有轉，往錢走5格。", "右轉，往前走5格"),
    ("本本回沖電做", "笨笨回充電座"),
    ("不准進臥式", "不准進臥室"),
    ("不准进卧室", "不准進臥室"),                                # OpenCC 會把「准」轉成「準」→ 要改回來
    ("准你進廚房", "准你進廚房"),
    ("不准進入室！", "不准進臥室！"),
    ("請不吝點贊 訂閱 轉發 打賞支持明鏡與點點欄目", ""),       # Whisper 在靜音時的幻覺
    ("", ""),
])
def test_clean_transcript(raw, expected):
    assert clean_transcript(raw) == expected


def test_transcribe_with_fake_backend():
    be = FakeBackend(["请往前走三格然后吸", "  "])
    tr = transcribe(tone(1.0, 0.1), backend=be)
    assert tr.text == "請往前走三格然後吸" and not tr.shout and tr.backend == "fake"
    assert transcribe(tone(1.0, 0.1), backend=be).note            # 辨識出空白 → 請再說一次
    assert "太短" in transcribe(tone(0.1, 0.1), backend=be).note
    assert "沒聽到" in transcribe(tone(1.0, 0.0005), backend=be).note
    assert transcribe(tone(1.0, 0.9), backend=FakeBackend()).shout


def test_connect_stt_off_and_custom(monkeypatch):
    monkeypatch.setenv("BENDAN_STT", "off")
    assert voice.connect_stt(verbose=False) is None
    be = FakeBackend()
    assert voice.connect_stt(be) is be and voice.stt_label() == be.label
    voice.connect_stt("off", verbose=False)


def test_voice_commands_are_flagged_in_history(session_factory):
    s = session_factory(1, "serious")
    drive_voice = s.preprocess("請往前走兩格", source="voice")
    res = s.think("請往前走兩格")
    s.apply("請往前走兩格", res)
    assert not drive_voice["handled"] and s.history[-1]["flags"][0] == "🎤 語音"
    s.stop()                                                     # 按鈕的「停」不算語音
    assert "🎤 語音" not in s.history[-1]["flags"]
    drive(s, "右轉")
    assert "🎤 語音" not in s.history[-1]["flags"]


def _wait(cond, timeout=5.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_widget_voice_flow(progress):
    pytest.importorskip("ipywidgets")
    from bendan.ui.widget_mode import WidgetGame
    ui = WidgetGame(0, "serious", tick=0.01, progress=progress, seed=0,
                    stt=FakeBackend(["请往前走三格然后吸", "左轉"]))
    try:
        assert "data-stt='whisper'" in ui.mic.value
        wav = base64.b64encode(tone(1.0, 0.9)).decode()          # 大聲 → 大吼
        ui.audio_in.value = json.dumps({"wav": wav, "auto": True, "id": 1})
        assert ui.audio_in.value == "" and ui.say.startswith("🎧")
        assert _wait(lambda: ui.session.history and ui.session.history[0]["cmd"].startswith("請往前走三格然後吸"))
        h = ui.session.history[0]
        assert h["cmd"].endswith("！！！") and h["flags"][0] == "🎤 語音" and "大吼" in h["tone"]
        assert any(e["type"] == "shout" for e in ui.events)
        _wait(lambda: ui.future is None and not ui.session.busy())
        # 取消「自動送出」：只放進輸入框，不會自己送出
        n = len(ui.session.history)
        ui.audio_in.value = json.dumps({"wav": base64.b64encode(tone(1.0, 0.1)).decode(), "auto": False, "id": 2})
        assert _wait(lambda: ui.cmd.value == "左轉")
        time.sleep(0.05)
        assert len(ui.session.history) == n
    finally:
        ui.quit()


def test_widget_without_whisper_uses_browser_mic(progress):
    pytest.importorskip("ipywidgets")
    from bendan.ui.widget_mode import WidgetGame
    ui = WidgetGame(0, "serious", tick=0.01, progress=progress, seed=0)
    try:
        assert "data-stt='browser'" in ui.mic.value
        ui.audio_in.value = json.dumps({"wav": "", "auto": True})
        assert "Whisper" in ui.say
    finally:
        ui.quit()


def test_forbid_rule_accepts_both_spellings(session_factory):
    s = session_factory(2, "serious")
    s.game.forbidden.clear()
    s.preprocess("不準進臥室")
    assert "臥室" in s.game.forbidden


def test_auto_voice_is_silent_when_whisper_is_missing(monkeypatch, capsys, progress):
    """課程伺服器沒有 Whisper：voice="auto" 不能在遊戲上方印「找不到 Whisper」（錄影片會拍到），改寫在 🎤 的提示文字。"""
    pytest.importorskip("ipywidgets")
    from bendan.ui import widget_mode
    from bendan.voice import stt as stt_mod

    def missing(*a, **k):
        raise ImportError("no whisper")
    monkeypatch.setattr(stt_mod, "MLXBackend", missing)
    monkeypatch.setattr(stt_mod, "FasterWhisperBackend", missing)
    monkeypatch.delenv("BENDAN_STT_URL", raising=False)
    monkeypatch.delenv("BENDAN_STT", raising=False)
    monkeypatch.setattr(voice.STATE, "backend", None)
    monkeypatch.setattr(widget_mode, "Progress", lambda *a, **k: progress)
    ui = widget_mode.play_widgets(level=0, mode="serious", seed=0, voice="auto", tts=False)
    try:
        assert "找不到 Whisper" not in capsys.readouterr().out
        assert "data-stt='browser'" in ui.mic.value and "沒有 Whisper" in ui.mic.value
    finally:
        ui.quit()
    voice.connect_stt("faster")                     # 明確指定要 Whisper 卻沒有 → 照樣提醒
    assert "找不到 Whisper" in capsys.readouterr().out
    voice.connect_stt("off", verbose=False)


# ---------- 🎤 持續聆聽 ----------
def test_mic_continuous_toggle_in_game_js():
    from bendan.ui.widget_mode import GAME_CSS, GAME_JS, mic_html
    # 點一下＝持續聆聽、再點一下關閉；按住超過 350 ms＝講一句
    assert "var HOLD_MS = 350;" in GAME_JS
    assert "if (listen.on) { contStop(); return; }" in GAME_JS
    assert "if (Date.now() - pressT < HOLD_MS) { pressN++; recAbort(); contStart(); }" in GAME_JS
    assert "recState.toggle" not in GAME_JS                     # 舊的「點一下錄、再點一下停」拿掉了
    # 聆聽中：輸入列加 bd-listening，CSS 藏起輸入框和送出鈕
    assert "bar.classList.toggle('bd-listening', on)" in GAME_JS
    assert ".bd-inputbar.bd-listening .bendan-cmd,.bd-inputbar.bd-listening .bendan-send{display:none!important}" in GAME_CSS
    for stt in ("Whisper", ""):
        m = mic_html(stt)
        assert "class='bd-listen'" in m and "點一下＝持續聆聽（再點一下關閉）" in m
    assert "按住＝講一句" in mic_html("Whisper")
    # 離開遊戲畫面就自動關掉
    assert "setInterval(listenGuard, 1000)" in GAME_JS and "'.bd-gamescreen'" in GAME_JS


def test_mic_continuous_vad_and_tts_guard_in_game_js():
    from bendan.ui.widget_mode import GAME_JS
    # Whisper：音量切句（自適應噪音門檻、前置 0.3 秒、靜音 0.8 秒、最長 15 秒、太短丟掉），一律自動送出
    for const in ("VAD_SILENCE_MS = 800", "VAD_PREROLL_MS = 300", "VAD_MAX_MS = 15000", "VAD_MIN_VOICE_MS = 300"):
        assert const in GAME_JS
    assert "Math.min(C.maxThr, Math.max(C.minRms, floor(now) * 3))" in GAME_JS
    assert "sendAudio(toPcm(s.chunks), rate, true, s.echo)" in GAME_JS
    assert "echoCancellation: true, noiseSuppression: true" in GAME_JS
    # 笨笨講話時照樣收音，交給回音模型判斷；持續聆聽開始時不會叫笨笨閉嘴，按住講話才會
    assert "TTS_GUARD_MS = 400" in GAME_JS and "u.onend = u.onerror = function () { tts.end = Date.now(); };" in GAME_JS
    assert "if (ttsBusy()) { L.seg = null;" not in GAME_JS
    assert "var lv = micLevel(rms, ms), loud = lv.loud;" in GAME_JS
    cont = GAME_JS[GAME_JS.index("async function contStart()"):GAME_JS.index("function vadFrame(")]
    assert "cancel" not in cont and "stopTTS" not in cont
    assert "if (pressing && id === pressN) stopTTS();" in GAME_JS
    # 瀏覽器辨識：continuous、每個 final 只送一次、斷掉自動重來、權限被擋就停
    assert "r.continuous = true" in GAME_JS and "r.interimResults = true" in GAME_JS and "r.lang = 'zh-TW'" in GAME_JS
    assert "if (sent[k]) continue;" in GAME_JS and "if (!tt || !heardOk(tt, t0)) continue;" in GAME_JS
    assert "setTimeout(browserRun, 300)" in GAME_JS
    assert "ev.error === 'not-allowed' || ev.error === 'service-not-allowed') { contStop(); toast(MIC_HELP, 0);" in GAME_JS


def test_widget_queues_newest_segment_while_transcribing(progress):
    """持續聆聽：上一段還在聽寫時，新的一段排隊（最多 1 段，新的蓋掉舊的），聽寫完自動接著做。"""
    pytest.importorskip("ipywidgets")
    import threading
    from bendan.ui.widget_mode import WidgetGame

    gate, heard = threading.Event(), []

    class SlowBackend(FakeBackend):
        def run(self, clip):
            heard.append(round(clip.seconds, 1))
            gate.wait(5)
            return f"第{len(heard)}句"

    ui = WidgetGame(0, "serious", tick=0.01, progress=progress, seed=0, stt=SlowBackend())
    try:
        def seg(sec, i):
            ui.audio_in.value = json.dumps({"wav": base64.b64encode(tone(sec, 0.1)).decode(), "auto": False, "id": i})
        seg(1.0, 1)
        assert _wait(lambda: heard == [1.0])
        seg(1.2, 2)
        seg(1.4, 3)                                      # 蓋掉排隊中的 1.2 秒那段
        assert "排隊" in ui.say and "上一句還在聽寫" not in ui.say
        assert ui.stt_pending is not None and ui.audio_in.value == ""
        gate.set()
        assert _wait(lambda: heard == [1.0, 1.4] and ui.stt_future is None and ui.stt_pending is None)
        assert _wait(lambda: ui.cmd.value == "第2句")
    finally:
        gate.set()
        ui.quit()


# ---------- 🎤 連續語音指令穩定度回歸測試 ----------
def test_widget_queues_voice_commands_while_thinking(progress):
    """連續下 3 次指令：模型還在想上一句時，新指令排隊接棒、不用 _talk() 講話蓋掉麥克風；自動回饋直接讓路。"""
    pytest.importorskip("ipywidgets")
    from concurrent.futures import Future
    from bendan.ui.widget_mode import WidgetGame

    ui = WidgetGame(0, "serious", tick=0.01, progress=progress, seed=0, tts=True)
    try:
        # 1) 模擬第 1 句指令還在等模型回覆
        f1 = Future()
        with ui._cmd_lock:
            ui.future_info = {"command": "往前走兩格", "kind": "command", "depth": 0, "t0": time.perf_counter()}
            ui.future = f1
        say_n_before = ui.say_n

        # 連下第 2、第 3 句語音指令：不該呼叫 _talk()（say_n 不變，才不會觸發 ttsBusy 擋麥克風），保留最新一句
        ui._take_input("左轉", source="voice")
        ui._take_input("右轉", source="voice")
        assert ui.say_n == say_n_before
        assert "右轉" in ui.say and ui._pending_cmd == ("右轉", "voice")

        # 第 1 句回覆完成 → 自動接棒執行排隊的「右轉」
        f1.set_result({"say": "往前！", "emotion": "普通", "actions": [{"op": "forward", "n": 1}]})
        ui._wake_up()
        assert _wait(lambda: any(h["cmd"] == "右轉" and h["flags"][0] == "🎤 語音" for h in ui.session.history))
        assert _wait(lambda: ui.future is None and ui._pending_cmd is None)

        # 2) 若目前卡住的是自動回饋回合（feedback），新語音指令直接捨棄它並立刻執行，不等回饋結束
        fb_fut = Future()
        fb_info = {"command": "自動回饋", "kind": "feedback", "depth": 1, "t0": time.perf_counter()}
        with ui._cmd_lock:
            ui.future_info = fb_info
            ui.future = fb_fut
        ui._take_input("左轉", source="voice")
        assert fb_info.get("discard") is True
        assert _wait(lambda: any(h["cmd"] == "左轉" and h["flags"][0] == "🎤 語音" for h in ui.session.history))
    finally:
        ui.quit()


def test_widget_voice_stop_bypasses_busy_llm(progress):
    """語音喊「停」就算模型還在想上一句，也要立刻煞車並捨棄舊 future 與排隊指令。"""
    pytest.importorskip("ipywidgets")
    from concurrent.futures import Future
    from bendan.ui.widget_mode import WidgetGame

    ui = WidgetGame(0, "serious", tick=0.01, progress=progress, seed=0)
    try:
        busy = Future()
        info = {"command": "往前走十格", "kind": "command", "depth": 0, "t0": time.perf_counter()}
        with ui._cmd_lock:
            ui.future_info = info
            ui.future = busy
            ui._pending_cmd = ("右轉", "voice")
        ui._take_input("停！", source="voice")
        assert info.get("discard") is True
        assert ui.future is None and ui._pending_cmd is None
        assert "煞車" in ui.say
        assert ui.session.history[-1]["cmd"] == "停！" and ui.session.history[-1]["flags"][0] == "🎤 語音"
    finally:
        ui.quit()


def test_widget_stt_wakes_loop_immediately(progress):
    """Whisper 辨識一完成就立刻喚醒背景迴圈，不用傻等下一個 tick。"""
    pytest.importorskip("ipywidgets")
    from bendan.ui.widget_mode import WidgetGame

    ui = WidgetGame(0, "serious", tick=2.0, progress=progress, seed=0, stt=FakeBackend(["左轉"]))
    try:
        t0 = time.perf_counter()
        ui.audio_in.value = json.dumps({"wav": base64.b64encode(tone(1.0, 0.1)).decode(), "auto": False, "id": 1})
        assert _wait(lambda: ui.cmd.value == "左轉", timeout=1.0)
        assert time.perf_counter() - t0 < 1.0
    finally:
        ui.quit()


def test_voice_reliability_guards_in_game_js():
    """前端語音穩定度防護：AudioContext resume／靜音輸出、VAD 噪音基準不漂移、16k 降採樣、TTS 防卡死、辨識防假死。"""
    from bendan.ui.widget_mode import GAME_JS
    # Chrome speechSynthesis.speaking 防卡死 & 留住 Utterance 參考避免 GC
    assert "tts.cur = u;" in GAME_JS
    assert "tts.maxMs =" in GAME_JS
    assert "now - tts.start > (tts.maxMs || 8000)" in GAME_JS
    # openMic 確保 AudioContext resume 且走靜音 GainNode
    assert "ctx.state === 'suspended'" in GAME_JS and "await ctx.resume()" in GAME_JS
    assert "var mute = ctx.createGain(); mute.gain.value = 0;" in GAME_JS
    # VAD 噪音基準：笨笨沒講話時才更新、取最近幾秒最小值、門檻有硬上限（行為測試見 test_echo_gate_*）
    assert "if (!ref) nz.push({ t: now, v: rms });" in GAME_JS and "var VAD_MAX_THR = 0.04;" in GAME_JS
    # 高取樣率（48 kHz）降採樣至 16 kHz 再轉 WAV base64
    assert "function downsample16k(pcm, rate)" in GAME_JS and "var ds = downsample16k(pcm, rate);" in GAME_JS
    # 瀏覽器辨識：InvalidStateError 自動重試而非關掉麥克風；靜默卡死逾 45 秒重啟
    assert "err.name === 'InvalidStateError' && listen.on" in GAME_JS
    assert "Date.now() - listen.lastAt > 45000" in GAME_JS


def test_stt_ready_timeout_and_executor_capacity(monkeypatch):
    """語音模型載入逾時要回傳明確提示、不能無限卡住；LLM 執行緒池容量足夠容納捨棄中的慢請求。"""
    from bendan import session as session_mod
    from bendan.voice import stt as stt_mod

    assert session_mod.EXECUTOR._max_workers >= 4
    assert "timeout=20.0" in open(stt_mod.__file__, encoding="utf-8").read()

    class NeverReady:
        def wait(self, timeout=None):
            return False

    monkeypatch.setattr(stt_mod.STATE, "backend", FakeBackend(["左轉"]))
    monkeypatch.setattr(stt_mod.STATE, "ready", NeverReady())
    tr = stt_mod.transcribe(tone(1.0, 0.1))
    assert tr.text == "" and "逾時" in tr.note


# ---------- 🔊 後端音檔 TTS（AEC 回音消除＋講話中插話）----------
def test_clean_tts_text_and_echo_filter():
    from bendan.voice import clean_tts_text, is_echo_transcript

    assert clean_tts_text("（轉頭）好啦往前走！🧹") == "好啦往前走！"
    spoken = "哎呀好痛喔！這面牆怎麼這麼硬啦！"
    # 笨笨自己的台詞（子字串或高重疊）→ 判定回音丟掉
    assert is_echo_transcript("這面牆怎麼這麼硬", spoken) is True
    assert is_echo_transcript("哎呀好痛喔好硬", spoken) is True
    assert is_echo_transcript("", spoken) is True
    # 玩家真插話（新指令／緊急煞車）→ 放行！
    assert is_echo_transcript("左轉", spoken) is False
    assert is_echo_transcript("往前走兩格然後吸", spoken) is False
    assert is_echo_transcript("停", spoken) is False
    assert is_echo_transcript("停", "等一下停下來看這面牆") is False   # 緊急煞車絕不誤殺
    # 辨識錯幾個同音字的回音照樣擋；只是字有重疊、順序不同的新指令要放行
    assert is_echo_transcript("哎呀好痛喔這面牆怎麼折麼硬", spoken) is True
    assert is_echo_transcript("去客廳掃地", "好啦我去廚房掃地") is False


def test_tts_synthesize_cache_and_fallback():
    from bendan.voice import TTS_STATE, FakeTTSBackend, connect_tts, synthesize

    TTS_STATE.clear_cache()
    be = FakeTTSBackend()
    assert connect_tts(be) is be
    r1 = synthesize("（開心）好啦往前走！🧹", emotion="得意", backend=be)
    r2 = synthesize("好啦往前走！", emotion="得意", backend=be)
    assert r1.audio_b64 and r1.mime == "audio/wav" and not r1.cached
    assert r2.audio_b64 == r1.audio_b64 and r2.cached and r2.latency_ms == 0.0
    assert len(be.calls) == 1                            # 第二次命中快取，不重打後端

    bad = FakeTTSBackend(fail=True)
    TTS_STATE.clear_cache()
    r3 = synthesize("測試失敗退回", backend=bad)
    assert r3.audio_b64 == "" and "RuntimeError" in r3.error
    assert connect_tts("off") is None


def test_widget_audio_tts_mode_and_echo_guard(progress):
    """WidgetGame 啟用音檔 TTS 時走 <audio> 通道，並過濾殘餘回音同時允許插話指令。"""
    pytest.importorskip("ipywidgets")
    from bendan.voice import TTS_STATE, FakeTTSBackend
    from bendan.ui.widget_mode import WidgetGame

    TTS_STATE.clear_cache()
    be = FakeTTSBackend()
    ui = WidgetGame(0, "serious", tick=0.01, progress=progress, seed=0,
                    stt=FakeBackend(["這面牆怎麼這麼硬", "左轉", "停"]), tts=True, tts_backend=be)
    try:
        assert '"ttsMode": "audio"' in ui._bot_html()
        ui._talk("哎呀好痛喔！這面牆怎麼這麼硬啦！")
        assert _wait(lambda: "bd-ttsjs" in ui.ttsw.value and '"b64": "' in ui.ttsw.value)
        assert '"fallback": false' in ui.ttsw.value

        # 1) 殘餘回音進 Whisper → 被過濾掉，不會變成指令
        n0 = len(ui.session.history)
        ui.audio_in.value = json.dumps({"wav": base64.b64encode(tone(1.0, 0.1)).decode(), "auto": True, "id": 1})
        assert _wait(lambda: ui.stt_future is None)
        time.sleep(0.05)
        assert len(ui.session.history) == n0

        # 2) 玩家真正插話「左轉」→ 立刻執行
        ui.audio_in.value = json.dumps({"wav": base64.b64encode(tone(1.0, 0.1)).decode(), "auto": True, "id": 2})
        assert _wait(lambda: any(h["cmd"] == "左轉" and h["flags"][0] == "🎤 語音" for h in ui.session.history))

        # 3) 玩家緊急插話「停」→ 立刻煞車
        ui.audio_in.value = json.dumps({"wav": base64.b64encode(tone(1.0, 0.1)).decode(), "auto": True, "id": 3})
        assert _wait(lambda: ui.session.history and ui.session.history[-1]["cmd"] == "停")
    finally:
        ui.quit()

    # 失敗時帶 fallback=true，前端無縫退回瀏覽器語音
    TTS_STATE.clear_cache()
    ui2 = WidgetGame(0, "serious", tick=0.01, progress=progress, seed=0, tts=True,
                     tts_backend=FakeTTSBackend(fail=True))
    try:
        ui2._talk("測試退回瀏覽器語音")
        assert _wait(lambda: '"fallback": true' in ui2.ttsw.value)
    finally:
        ui2.quit()


def test_audio_tts_aec_bargein_in_game_js():
    """前端音檔 TTS、WebRTC AEC 參數與插話打斷關鍵字檢查。"""
    from bendan.ui.widget_mode import GAME_JS
    assert "autoGainControl: true" in GAME_JS
    assert "function isEchoText(heard)" in GAME_JS
    assert "function ttsSync()" in GAME_JS
    assert "new Audio('data:'" in GAME_JS
    # 插話：蓋過預估回音 BARGE_MS 才打斷（不是聽到任何聲音就打斷，避免自己的回音打斷自己）
    assert "if (lv.barge && ttsPlaying()) stopTTS();" in GAME_JS and "var BARGE_MS = 300;" in GAME_JS
    assert "tts.env = null; echoEnvelope(d.b64, a);" in GAME_JS
    # 瀏覽器辨識：另開一路量音量，回音時段要量到主人聲音、而且字不像台詞才收
    assert "monitorStart();" in GAME_JS and "return h.userMs >= BARGE_MS && !isEchoText(text);" in GAME_JS


def test_widget_act_cmd_channel_and_autosend_in_game_js(progress):
    """語音／輸入框改走帶唯一 id 的 act_in 指令通道，並支援系統聽寫（Win+H）與卡住 interim 的靜默自動送出。"""
    pytest.importorskip("ipywidgets")
    from bendan.ui.widget_mode import GAME_JS, WidgetGame

    # 前端檢查：可靠指令通道、系統聽寫 1.5 秒自動送出、SpeechRecognition 卡在 interim 1.2 秒自動送出
    assert "py('cmd', { text: v, source: source });" in GAME_JS
    assert "var DICTATE_SEND_MS = 1500;" in GAME_JS
    assert "function scheduleDictateSend(e)" in GAME_JS
    assert "var INTERIM_COMMIT_MS = 1200;" in GAME_JS
    assert "committed = true;" in GAME_JS

    # 後端檢查：連送兩次完全相同的語音指令都能確實執行且標記 🎤 語音
    ui = WidgetGame(0, "serious", tick=0.01, progress=progress, seed=0)
    try:
        ui.act_in.value = json.dumps({"a": "cmd", "v": {"text": "左轉", "source": "voice"}, "id": 1})
        assert _wait(lambda: len(ui.session.history) == 1 and ui.future is None and not ui.session.busy())
        ui.act_in.value = json.dumps({"a": "cmd", "v": {"text": "左轉", "source": "voice"}, "id": 2})
        assert _wait(lambda: len(ui.session.history) == 2 and ui.future is None and not ui.session.busy())
        assert all(h["cmd"] == "左轉" and h["flags"][0] == "🎤 語音" for h in ui.session.history)
    finally:
        ui.quit()


# ---------- 🎤 回音模型（makeEchoGate）：抽出前端那段 JS，用 node 跑模擬 ----------
_GATE_SIM = r"""
const SR = 16000, FR = 2048, MS = FR / SR * 1000;        // 跟 contStart 一樣：16 kHz、每段 2048 點（128 ms）
const C = { minRms: 0.012, maxThr: 0.04, noiseWinMs: 5000, calWinMs: 6000, calMinMs: 700, bargeMs: 300, checkMs: 900,
            pct: { env: 0.85, flat: 0.9 }, margin: { env: 2, flat: 3 } };   // 跟 widget_mode.py 的 gate 設定一樣
let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const jitter = (x, j) => x * (1 - j + 2 * j * rnd());
const out = {};

// 1) 背景噪音 0.01，主人連講 6 句（每句 2 秒 0.12，中間停 1.5 秒）：每一句都要收得到，門檻不能越來越高
{
  const g = makeEchoGate(C); let t = 0, heard = 0, thrs = [];
  for (let i = 0; i < 40; i++) { g.frame(jitter(0.01, 0.2), MS, t, null); t += MS; }
  for (let n = 0; n < 6; n++) {
    let loud = 0;
    for (let i = 0; i < 16; i++) { if (g.frame(jitter(0.12, 0.5), MS, t, null).loud) loud++; t += MS; }
    if (loud >= 8) heard++;
    for (let i = 0; i < 12; i++) { g.frame(jitter(0.01, 0.2), MS, t, null); t += MS; }
    thrs.push(g.noiseThr(t));
  }
  out.repeat = { heard, thrs };
}
// 2) 很吵的環境（噪音 0.03）講完，回到安靜：門檻永遠 <= 上限，5 秒內回到安靜時的門檻
{
  const g = makeEchoGate(C); let t = 0, maxThr = 0;
  for (let i = 0; i < 80; i++) { g.frame(jitter(0.05, 0.3), MS, t, null); maxThr = Math.max(maxThr, g.noiseThr(t)); t += MS; }
  for (let i = 0; i < 45; i++) { g.frame(jitter(0.008, 0.2), MS, t, null); t += MS; }
  out.noisy = { maxThr, after: g.noiseThr(t) };
}
// 3) 笨笨講話（照音檔波形 env，回音比例 0.3，喇叭延遲 2 段）：主人沒講話 → 不能有任何一段被當成主人；
//    第二句時主人插話（0.2）→ 300～400 ms 內要判定插話
{
  const g = makeEchoGate(C); let t = 0, falseLoud = 0, bargeAt = -1;
  const env = Array.from({ length: 400 }, (_, i) => 0.05 + 0.25 * Math.abs(Math.sin(i / 3)));   // 音節起伏
  for (let i = 0; i < 20; i++) { g.frame(jitter(0.008, 0.2), MS, t, null); t += MS; }
  for (let line = 0; line < 2; line++) {
    for (let i = 0; i < 60; i++) {
      const lagIdx = Math.max(0, i - 2);
      const ref = { kind: 'env', v: Math.max(env[i], env[Math.max(0, i - 1)], env[Math.max(0, i - 2)], env[Math.max(0, i - 3)]), strong: true };
      let mic = 0.3 * env[lagIdx] + jitter(0.008, 0.2);
      const user = line === 1 && i >= 30;
      if (user) mic += jitter(0.2, 0.3);
      const r = g.frame(mic, MS, t, ref);
      if (!user && r.loud) falseLoud++;
      if (user && r.barge && bargeAt < 0) bargeAt = (i - 30 + 1) * MS;
      t += MS;
    }
  }
  out.echo = { falseLoud, bargeAt, k: g.k('env') };
  // 喇叭突然調大 4 倍：最多被自己打斷兩次，之後重新校正，不再打斷
  let falseBarges = [];
  for (let line = 0; line < 5; line++) {
    let n = 0;
    for (let i = 0; i < 40; i++) {
      const ref = { kind: 'env', v: Math.max(env[i], env[Math.max(0, i - 1)], env[Math.max(0, i - 2)], env[Math.max(0, i - 3)]), strong: true };
      const r = g.frame(1.2 * env[Math.max(0, i - 2)] + jitter(0.008, 0.2), MS, t, ref); t += MS;
      if (r.barge) { n++; break; }                          // 插話 → 笨笨閉嘴（這句後面不播了）
    }
    for (let i = 0; i < 10; i++) { g.frame(jitter(0.008, 0.2), MS, t, i < 4 ? { kind: 'env', v: 0.01, strong: false } : null); t += MS; }
    falseBarges.push(n);
  }
  out.louder = falseBarges;
}
// 4) 系統語音（flat，不知道波形）：回音 0.02～0.06 起伏，主人沒講話 → 不能被當成插話；主人大聲講 → 要能插話
{
  const g = makeEchoGate(C); let t = 0, falseBarge = 0, bargeAt = -1;
  for (let i = 0; i < 120; i++) {
    const user = i >= 90, ref = { kind: 'flat', v: 1, strong: true };
    let mic = 0.02 + 0.04 * Math.abs(Math.sin(i / 2.5)) * rnd();
    if (user) mic += jitter(0.25, 0.2);
    const r = g.frame(mic, MS, t, ref);
    if (!user && r.barge) falseBarge++;
    if (user && r.barge && bargeAt < 0) bargeAt = (i - 90 + 1) * MS;
    t += MS;
  }
  out.flat = { falseBarge, bargeAt };
}
// 5) 笨笨講完以後：回音門檻不能留下來，安靜講話照樣收得到
{
  const g = makeEchoGate(C); let t = 0;
  for (let i = 0; i < 20; i++) { g.frame(0.008, MS, t, null); t += MS; }
  for (let i = 0; i < 60; i++) { g.frame(0.1, MS, t, { kind: 'flat', v: 1, strong: true }); t += MS; }
  out.after = { quietVoiceLoud: g.frame(0.05, MS, t, null).loud };
  const s = g.since(t - 20 * MS);
  out.since = s;
}
console.log(JSON.stringify(out));
"""


def _run_gate_sim():
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        pytest.skip("沒有 node：跳過前端回音模型模擬")
    from bendan.ui.widget_mode import GAME_JS
    start, end = GAME_JS.index("// ==ECHOGATE=="), GAME_JS.index("// ==/ECHOGATE==")
    code = GAME_JS[start:end] + _GATE_SIM
    res = subprocess.run([node, "-e", code], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


def test_echo_gate_threshold_never_ratchets():
    """連講好幾句、或很吵之後：背景噪音門檻不會越調越高，每一句都收得到。"""
    out = _run_gate_sim()
    assert out["repeat"]["heard"] == 6
    assert max(out["repeat"]["thrs"]) <= 0.04 and max(out["repeat"]["thrs"]) - min(out["repeat"]["thrs"]) < 0.01
    assert out["noisy"]["maxThr"] <= 0.04 + 1e-9                  # 硬上限
    assert out["noisy"]["after"] <= 0.03                           # 安靜 5 秒後回到低門檻
    assert out["after"]["quietVoiceLoud"] is True                 # 笨笨講完，回音門檻不殘留


def test_echo_gate_ignores_own_voice_but_allows_barge_in():
    """笨笨講話時：自己的回音一段都不算主人；主人插話 300～400 ms 內判定插話。"""
    from bendan.ui.widget_mode import GAME_JS
    assert "bargeMs: BARGE_MS, checkMs: 900," in GAME_JS and "margin: { env: 2, flat: 3 }" in GAME_JS   # 模擬用的設定要跟正式的一樣
    out = _run_gate_sim()
    assert out["echo"]["falseLoud"] == 0
    assert 0 < out["echo"]["bargeAt"] <= 400
    assert 0.2 < out["echo"]["k"] < 0.5                            # 學到的回音比例接近真實的 0.3
    assert sum(out["louder"]) <= 2 and out["louder"][-1] == 0 and out["louder"][-2] == 0   # 喇叭調大：最多誤判兩次
    assert out["flat"]["falseBarge"] == 0
    assert 0 < out["flat"]["bargeAt"] <= 400
    assert out["since"]["echo"] is True


def test_widget_skips_echo_filter_when_robot_was_silent(progress):
    """前端說錄音時笨笨沒在講話（echo=false）→ 就算字跟笨笨上一句很像也照收；echo=true 才擋。"""
    pytest.importorskip("ipywidgets")
    from bendan.ui.widget_mode import WidgetGame

    ui = WidgetGame(0, "serious", tick=0.01, progress=progress, seed=0,
                    stt=FakeBackend(["往前走兩格", "往前走兩格"]), tts=True)
    try:
        ui._talk("好啦我往前走兩格")                    # 沒有音檔後端（瀏覽器語音）也要記下台詞
        n0 = len(ui.session.history)
        ui.audio_in.value = json.dumps({"wav": base64.b64encode(tone(1.0, 0.1)).decode(), "auto": True, "id": 1, "echo": True})
        assert _wait(lambda: ui.stt_future is None)
        time.sleep(0.05)
        assert len(ui.session.history) == n0            # 笨笨在講話時錄到、字又一樣 → 回音
        ui.audio_in.value = json.dumps({"wav": base64.b64encode(tone(1.0, 0.1)).decode(), "auto": True, "id": 2, "echo": False})
        assert _wait(lambda: any(h["cmd"] == "往前走兩格" for h in ui.session.history[n0:]))
    finally:
        ui.quit()
