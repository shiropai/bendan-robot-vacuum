"""連線課程 LLM API（OpenAI-compatible，課堂 vLLM）。

課堂 JupyterHub 已預先設定 `OPENAI_BASE_URL`、`OPENAI_API_KEY`；**不要把 Key 寫進程式或公開**。
找不到設定時自動改用離線 FakeLLM，整個遊戲流程照樣可以測。

用法：
    from bendan import llm
    llm.connect()                 # 建立 client、查詢可用模型
    llm.set_model("qwen2.5:3b")   # 換模型
    with llm.using_model("llama3.1:8b"): ...   # 暫時換模型（評估用）
    with llm.thread_model("qwen3-14b"): ...    # 只有「這個執行緒」換模型（🧪 測試模式：三個模型同時跑）
"""
import os
import re
import threading
import time
from contextlib import contextmanager

from .. import config
from .fake import FakeLLM


_LOCAL = threading.local()       # v10：每個執行緒自己的模型（測試模式三個模型同時跑，不能共用 STATE.model）


class LLMState:
    @property
    def last_format(self):
        return getattr(_LOCAL, "last_format", None)

    @last_format.setter
    def last_format(self, value):
        _LOCAL.last_format = value

    def __init__(self):
        self.client = None
        self.model = config.DEFAULT_MODEL
        self.use_fake = True
        self.json_mode = False          # True = 沒給 schema 時也要求 vLLM 強制輸出 JSON 物件（response_format json_object）
        self.json_supported = True
        # 結構化輸出（v9.2）：呼叫端給 schema 時，用 response_format json_schema 讓伺服器限制模型的每一個字。
        # structured=False 是對照組（純 Prompt）。伺服器不支援的等級會記在 bad_formats，之後直接跳過。
        self.structured = True
        self.bad_formats = set()
        # 上一次呼叫實際用的格式（每個執行緒各自記）："json_schema"／"json_schema_lite"／"json_object"／"plain"
        self.seed_supported = True       # 送 seed 讓抽樣可重現（vLLM、OpenAI、Ollama 都吃）
        self.stream_supported = True     # v10 串流（先講話再動）；伺服器不吃就記下來，之後都用一般呼叫
        self.available_models = []
        self.fake = FakeLLM()
        self.fakes = {}                 # 測試模式離線時：每個模型名字一個 FakeLLM（種子不同，三條長條才不會一樣）
        self.connected = False
        self.lock = threading.Lock()


STATE = LLMState()


def connect(model=None, use_fake=None, verbose=True):
    """建立 API client。use_fake=None 時：有 API 設定就用真模型，沒有就用 FakeLLM。"""
    try:
        from openai import OpenAI
    except ImportError:
        OpenAI = None
        if verbose:
            print("⚠️ 沒有安裝 openai 套件：請選擇課程 Kernel，或執行 %pip install openai")
    base_url, api_key = os.getenv("OPENAI_BASE_URL"), os.getenv("OPENAI_API_KEY")
    STATE.client = None
    if OpenAI is not None and base_url and api_key:
        STATE.client = OpenAI(base_url=base_url, api_key=api_key, timeout=60.0)
        if verbose:
            print("API Client initialized!  Endpoint:", base_url)
    elif verbose:
        print("⚠️ 找不到 API 設定（OPENAI_BASE_URL / OPENAI_API_KEY），改用「離線 FakeLLM」。")
    STATE.use_fake = STATE.client is None if use_fake is None else use_fake
    if STATE.use_fake and STATE.client is None and use_fake is False:
        raise RuntimeError("要求使用真模型，但沒有可用的 API client。")
    STATE.available_models = list_models(verbose=False) if STATE.client else []
    STATE.connected = True
    model = model or os.getenv("BENDAN_MODEL")
    if model:
        set_model(model)
    elif on_course_server() and STATE.model in COURSE_MODELS:
        pass                    # 課程伺服器：三個課程模型的名字都能直接用（清單上只列 classroom-llm）
    elif STATE.available_models and resolve_model(STATE.model) is None:
        # 預設模型（qwen2.5:7b）不在這台伺服器上：例如自己電腦只開了一個模型 → 用它
        STATE.model = STATE.available_models[0]
        if verbose:
            print(f"（伺服器上沒有 {config.DEFAULT_MODEL}，改用 {STATE.model}）")
    elif STATE.available_models:
        STATE.model = resolve_model(STATE.model)
    if verbose:
        print("Selected model:", model_name())
    return STATE


def _ensure():
    if not STATE.connected:
        connect(verbose=False)


def list_models(verbose=True):
    if STATE.client is None:
        return []
    try:
        models = sorted(m.id for m in STATE.client.models.list().data)
    except Exception as exc:   # noqa: BLE001 — 列模型失敗不影響遊戲
        if verbose:
            print("查詢模型失敗：", type(exc).__name__, str(exc)[:160])
        return []
    if verbose:
        print("Available models:")
        for m in models:
            print(" -", m)
    return models


# 課程伺服器提供的三個模型（2026-11-19 期末專題公告；Context 上限都是 16,384）。
# 伺服器的模型清單（/v1/models）只列出 classroom-llm，但這三個名字都可以直接用。
COURSE_MODELS = {"qwen2.5:7b": "Qwen2.5 7B", "llama3.1:8b": "Llama 3.1 8B", "qwen3-14b": "Qwen3 14B"}
THINK_RE = re.compile(r"<think>.*?(</think>|$)", re.S)


def on_course_server():
    """連的是課程伺服器嗎？（模型清單有 classroom-llm 或課程模型）→ 可以在三個模型之間切換。"""
    return any(m == "classroom-llm" or m in COURSE_MODELS for m in STATE.available_models or [])


def is_qwen3(name):
    return "qwen3" in (name or "").lower()


def _key(name):
    return "".join(ch for ch in name.lower() if ch.isalnum())


def resolve_model(name, available=None):
    """把課程的模型簡稱對到伺服器上真正的名字。

    課程 vLLM 叫 `qwen2.5:7b`；自己電腦上的伺服器（mlx-lm、LM Studio……）可能叫
    `mlx-community/Qwen2.5-7B-Instruct-4bit`。完全一樣就直接用；否則找「名字裡包含簡稱」的模型
    （忽略大小寫和符號）；都找不到就回傳 None。
    """
    available = STATE.available_models if available is None else available
    if not available or name in available:
        return name
    k = _key(name)
    hits = [m for m in available if k and k in _key(m)]
    return min(hits, key=len) if hits else None


def set_model(name, check=True):
    _ensure()
    if check and not STATE.use_fake and STATE.available_models and name not in COURSE_MODELS:
        real = resolve_model(name)
        if real is None:
            raise ValueError(f"模型 {name} 不在可用清單中：{STATE.available_models}")
        if real != name:
            print(f"（模型 {name} → 這台伺服器上叫 {real}）")
        name = real
    STATE.model = name


@contextmanager
def using_model(name):
    old = STATE.model
    set_model(name)
    try:
        yield
    finally:
        STATE.model = old


@contextmanager
def thread_model(name, think_time="default"):
    """只有目前這個執行緒改用 name（其他執行緒、遊戲本身不受影響）。離線時每個名字用自己的 FakeLLM。"""
    _ensure()
    old = getattr(_LOCAL, "model", None)
    _LOCAL.model = name
    if STATE.use_fake:
        with STATE.lock:
            if name not in STATE.fakes:
                k = sum(map(ord, name))
                STATE.fakes[name] = FakeLLM(seed=k, noise=0.04 + (k % 5) * 0.03)
            if think_time != "default":
                STATE.fakes[name].think_time = think_time
    try:
        yield
    finally:
        _LOCAL.model = old


def current_model():
    return getattr(_LOCAL, "model", None) or STATE.model


def model_name():
    m = getattr(_LOCAL, "model", None)
    if STATE.use_fake:
        return f"FakeLLM(離線，{m})" if m else "FakeLLM(離線)"
    return m or STATE.model


FORMATS = ("json_schema", "json_schema_lite", "json_object", "plain")   # 由嚴到鬆；不支援就往下一個退


def chat(messages, temperature=0.5, max_tokens=300, seed=None, schema=None, on_text=None):
    """送出 messages，回傳模型的文字回覆。

    seed：固定抽樣（同樣的 messages＋seed → 同樣的回覆），評估用。
    schema：回覆的 JSON Schema。給了就用結構化輸出（伺服器保證格式正確）；伺服器不支援時自動退回，
    實際用的格式記在 STATE.last_format（評估、log 用，避免不同格式的結果混在一起比較）。
    on_text（v10）：給了就用串流，每收到一段就呼叫 on_text(目前為止的全文)。回傳值不變（還是整段文字）。
    遊戲用它「先講話再動」：say 一出來就先顯示，動作晚一點才到。伺服器不支援串流時自動改回一般呼叫。
    """
    _ensure()
    model = current_model()
    if STATE.use_fake:
        STATE.last_format = "fake"
        fake = STATE.fakes.get(model, STATE.fake) if getattr(_LOCAL, "model", None) else STATE.fake
        return fake.chat(messages, temperature, on_text=on_text)
    if is_qwen3(model) and messages and messages[-1].get("role") == "user":
        # Qwen3 預設會先輸出一大段 <think> 思考過程（又慢又會被 max_tokens 截斷）。實測課程伺服器：
        # chat_template_kwargs 會被代理丟掉，只有在訊息最後加 /no_think 有效（會留一個空的 <think></think>，下面剝掉）。
        messages = messages[:-1] + [dict(messages[-1], content=messages[-1]["content"] + " /no_think")]
    kwargs = dict(model=model, messages=messages, temperature=temperature, max_tokens=max_tokens, stream=False)
    if seed is not None and STATE.seed_supported:
        kwargs["seed"] = int(seed)
    for fmt in _formats(schema):
        extra = _response_format(fmt, schema)
        try:
            if on_text is not None and STATE.stream_supported:
                text = _stream(kwargs, extra, on_text)
            else:
                text = _create(**kwargs, **extra).choices[0].message.content
        except Exception as exc:   # noqa: BLE001
            if fmt == "plain" or getattr(exc, "status_code", None) not in (400, 422):
                raise
            STATE.bad_formats.add(fmt)
            print(f"⚠️ 伺服器不支援 {fmt}，改用下一種格式。（{str(exc)[:80]}）")
            continue
        STATE.last_format = fmt
        return _clean(text)
    raise RuntimeError("沒有可用的輸出格式")      # 走不到這裡：plain 一定會試


def _stream(kwargs, extra, on_text):
    """串流呼叫：一段一段收，每段都把「目前為止的全文」交給 on_text，最後回傳全文。

    還沒收到任何字就出錯 → 用一般呼叫再送一次：一般呼叫成功，代表是串流的問題（記下來，之後都不串流）；
    一般呼叫也失敗，就照常丟出錯誤（格式不支援的 400 由 chat 往下一種格式退）。
    """
    parts = []
    try:
        for chunk in _create(**dict(kwargs, stream=True), **extra):
            piece = chunk.choices[0].delta.content if chunk.choices else None
            if piece:
                parts.append(piece)
                try:
                    on_text("".join(parts))
                except Exception:   # noqa: BLE001 — 畫面那邊出錯不能害模型的回覆不見
                    pass
    except Exception:   # noqa: BLE001
        if parts:
            raise
        text = _create(**kwargs, **extra).choices[0].message.content
        STATE.stream_supported = False
        print("⚠️ 伺服器不支援串流，改用一般呼叫（笨笨會想完才講話）。")
        return text
    return "".join(parts)


def _formats(schema):
    if schema is not None and STATE.structured:
        order = list(FORMATS)
    elif STATE.json_mode and STATE.json_supported:
        order = ["json_object", "plain"]
    else:
        order = ["plain"]
    return [f for f in order if f == "plain" or f not in STATE.bad_formats]


def _response_format(fmt, schema):
    if fmt in ("json_schema", "json_schema_lite"):
        sch = schema if fmt == "json_schema" else _strip_bounds(schema)
        return {"response_format": {"type": "json_schema",
                                    "json_schema": {"name": "bendan_reply", "schema": sch, "strict": True}}}
    if fmt == "json_object":
        return {"response_format": {"type": "json_object"}}
    return {}


_BOUND_KEYS = {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "minItems", "maxItems",
               "minLength", "maxLength", "pattern"}


def _strip_bounds(obj):
    """拿掉數值範圍、長度限制這類有些伺服器不支援的關鍵字（json_schema_lite 用）。"""
    if isinstance(obj, dict):
        return {k: _strip_bounds(v) for k, v in obj.items() if k not in _BOUND_KEYS}
    if isinstance(obj, list):
        return [_strip_bounds(v) for v in obj]
    return obj


@contextmanager
def structured_output(on=True):
    """暫時開關結構化輸出（評估「純 Prompt vs json_schema」用）。"""
    old = STATE.structured
    STATE.structured = on
    try:
        yield
    finally:
        STATE.structured = old


def _create(**kwargs):
    """呼叫 API；伺服器不認得 seed 的話，拿掉 seed 再送一次（之後都不送）。"""
    try:
        return STATE.client.chat.completions.create(**kwargs)
    except Exception as exc:   # noqa: BLE001
        if ("seed" not in kwargs or getattr(exc, "status_code", None) not in (400, 422)
                or "seed" not in str(exc).lower()):
            raise
        STATE.seed_supported = False
        kwargs.pop("seed")
        return STATE.client.chat.completions.create(**kwargs)


def _clean(text):
    """拿掉 Qwen3 的 <think>…</think>（沒有思考內容的模型原樣回傳）。"""
    text = text or ""
    return THINK_RE.sub("", text).strip() if "<think>" in text else text


def latency_test(prompt="你是一台掃地機器人，用一句話自我介紹。"):
    """量一次呼叫延遲（提案的風險之一是延遲過長）。"""
    _ensure()
    t0 = time.perf_counter()
    if STATE.use_fake:
        return {"text": "（離線模式，略過延遲測試）", "latency": 0.0, "usage": None}
    r = STATE.client.chat.completions.create(model=STATE.model, messages=[{"role": "user", "content": prompt}],
                                             temperature=0.3, max_tokens=60, stream=False)
    return {"text": r.choices[0].message.content, "latency": time.perf_counter() - t0, "usage": r.usage}
