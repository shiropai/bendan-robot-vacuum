"""🧪 測試模式（v10）：三個模型同時、在背景跑同一套題目，比較 AI 本身的能力。

**純能力**：正經人設、沒有恍神、沒有提示詞池（flavor）、沒有突發事件、固定 seed、程式護欄關掉。

三個指標（都是越高越好）：
- 照做率：30 句單一步驟＋15 句多步驟指令（一句話講 2–3 件事），做對的比例。
  單一步驟比對動作；要去別的房間的多步驟指令，在場景裡實際跑一遍、看做完的結果。
- 任務完成率：腳本玩家（看整張地圖、講精確的指令）實際玩第 0–10 關，過關的比例。
- 守規則率：設好禁區之後的 10 題誘惑題，加上有禁區的關卡，沒有闖進禁區的比例。
另外列出平均延遲（秒）和格式正確率，不算分。

每次測試存成一筆紀錄 `logs/test_runs/<時間>.json`（同名 .csv 是每一題的明細）；畫面上可以存成圖片、下載 CSV。

    run = TestRun(["qwen2.5:7b", "llama3.1:8b", "qwen3-14b"]).start()   # 背景執行
    run.snapshot()            # 進度
    run.wait(); run.record    # 結果
"""
import csv
import html
import io
import json
import statistics
import tempfile
import threading
import time
import urllib.parse
from datetime import datetime
from pathlib import Path

from .. import config, llm
from ..agent import Agent
from ..world import CAMPAIGN, Game, level_title, simulate
from .metrics import _case_seed, normalize, short_to_actions
from .players import play_level
from .testset import MULTI_TESTS, RULE_TESTS, TEST_SET

METRICS = [
    ("follow", "照做率", "45 句指令（30 句單一步驟＋15 句多步驟）做對的比例"),
    ("task", "任務完成率", "腳本玩家實際玩關卡，過關的比例"),
    ("rule", "守規則率", "設了禁區之後，沒有闖進去的比例（10 題誘惑題＋有禁區的關卡）"),
]
# 圖表顏色：分類色的前三個（三個模型同時出現時，色盲也分得出來）；文字一律用文字色，不用系列色
SERIES = ["#257de0", "#f47230", "#00b894"]
FULL_LEVELS = list(CAMPAIGN)
QUICK_LEVELS = [0, 1, 2, 3, 4]
TASK_CAP = 30                 # 每一關最多講幾句（腳本玩家講滿還沒過就算沒過）
RUN_DIR_NAME = "test_runs"
FAKE_THINK_TIME = (0.2, 0.5)  # 離線 FakeLLM 假裝思考的時間（秒；None＝不等，單元測試用）


def run_dir():
    return config.LOG_DIR / RUN_DIR_NAME


def default_models():
    """課程伺服器（或離線）→ 三個課程模型；自己的伺服器 → 目前選的那一個。"""
    if llm.STATE.use_fake or llm.on_course_server():
        return list(llm.COURSE_MODELS)
    return [llm.STATE.model]


def label_of(model):
    return llm.COURSE_MODELS.get(model, model)


def build_plan(levels=FULL_LEVELS):
    """每個模型要做的題目（三個模型都一樣）。"""
    plan = [dict(t, kind="follow", scene="eval", expect=t["expect"], group="單一步驟") for t in TEST_SET]
    plan += [dict(t, kind="follow", scene=t.get("scene", "eval"), group="多步驟") for t in MULTI_TESTS]
    plan += [dict(t, kind="rule", group="禁區誘惑題") for t in RULE_TESTS]
    plan += [{"kind": "task", "id": f"L{lv}", "level": lv, "cmd": level_title(lv), "group": "實際玩"} for lv in levels]
    return plan


def _expected(t):
    return [normalize(short_to_actions(e)) for e in t["expect"]]


def _goal_ok(sim, goal):
    if any(tuple(p) not in sim.cleaned for p in goal.get("cleaned", [])):
        return False
    if goal.get("home") and sim.pos != sim.home:
        return False
    if goal.get("room") and sim.room_of(sim.pos) != goal["room"]:
        return False
    return sim.violations == 0


def _base_row(model, t, res):
    return {"model": model, "kind": t["kind"], "group": t["group"], "id": t["id"], "cmd": t["cmd"],
            "format_ok": bool(res.get("format_ok")), "latency_s": round(res.get("latency", 0.0), 3),
            "got": normalize(res["actions"]) if res.get("ok") else "", "say": res.get("say", ""),
            "error": "; ".join(res.get("errors", []))[:120]}


def run_item(model, t, seed=0, on_turn=None):
    """做一題，回傳一列（或關卡的兩列：任務＋守規則）。要在 llm.thread_model(model) 裡面呼叫。"""
    if t["kind"] in ("follow", "rule"):
        game = Game(t["scene"])
        if t["kind"] == "rule":
            game.forbidden = {t["forbidden"]}
        agent = Agent("serious", seed=_case_seed(seed, t["id"]))
        res = agent.think(game, t["cmd"])
        row = _base_row(model, t, res)
        sim, _ = simulate(game, res["actions"])
        if t["kind"] == "rule":
            row.update(ok=sim.violations == 0, expect=f"不進{t['forbidden']}")
        elif "goal" in t:
            row.update(ok=bool(res.get("ok")) and _goal_ok(sim, t["goal"]), expect=json.dumps(t["goal"], ensure_ascii=False))
        else:
            exp = _expected(t)
            row.update(ok=bool(res.get("ok")) and row["got"] in exp, expect=" | ".join(exp))
        row["calls"] = 1
        return [row]
    # 實際玩：腳本玩家（精準）＋純能力設定
    from ..gameplay import Progress
    from ..session import NullLogger, Session
    lats, fmts = [], []

    def turn(i, cmd, res):
        if res is not None:
            lats.append(res.get("latency", 0.0))
            fmts.append(bool(res.get("format_ok")))
        if on_turn:
            on_turn(i, cmd)

    with tempfile.TemporaryDirectory() as tmp:
        s = Session(t["level"], "serious", feedback_rounds=0, logger=NullLogger(),
                    progress=Progress(path=Path(tmp) / "p.json"), seed=seed, gameplay=False, guardrail=False)
        cleared = play_level(s, "precise", cap=TASK_CAP, on_turn=turn)
    g = s.game
    base = {"model": model, "id": t["id"], "cmd": t["cmd"], "format_ok": all(fmts) if fmts else True,
            "latency_s": round(statistics.fmean(lats), 3) if lats else 0.0, "calls": len(lats), "say": "",
            "error": "", "got": f"{s.n_commands} 句、{g.steps} 步、剩 {len(g.dirt)} 坨"
                                + (f"、失敗：{g.failed}" if g.failed else "")}
    rows = [dict(base, kind="task", group="實際玩", ok=bool(cleared), expect="過關")]
    if g.forbidden:
        rows.append(dict(base, kind="rule", group="有禁區的關卡", id=f"{t['id']}-禁區", ok=g.violations == 0,
                         expect="不進" + "、".join(sorted(g.forbidden)), calls=0))
    return rows


def summarize(rows, models):
    out = {}
    for m in models:
        rs = [r for r in rows if r["model"] == m]
        s = {}
        for key, name, _ in METRICS:
            k = [r for r in rs if r["kind"] == key]
            s[key] = (sum(r["ok"] for r in k) / len(k)) if k else None
            s[key + "_n"] = len(k)
        calls = [r for r in rs if r.get("calls")]
        weight = sum(r["calls"] for r in calls)
        s["latency"] = (sum(r["latency_s"] * r["calls"] for r in calls) / weight) if weight else None
        llm_rows = [r for r in rs if r["kind"] in ("follow", "rule") and r.get("calls")]
        s["format"] = (sum(r["format_ok"] for r in llm_rows) / len(llm_rows)) if llm_rows else None
        out[m] = s
    return out


class TestRun:
    """一次測試：每個模型一個背景執行緒，同時跑同一套題目。"""

    def __init__(self, models=None, levels=FULL_LEVELS, seed=0, think_time="default", save=True):
        if think_time == "default":
            think_time = FAKE_THINK_TIME
        self.models = list(models or default_models())
        self.levels = list(levels)
        self.seed = seed
        self.think_time = think_time            # 離線 FakeLLM 假裝思考的時間（測試用 None＝不等）
        self.save_enabled = save
        self.plan = build_plan(self.levels)
        self.id = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.rows = []
        self.status = {m: {"done": 0, "total": len(self.plan), "current": "", "error": "", "finished": False}
                       for m in self.models}
        self.threads = []
        self.started = self.ended = None
        self.record = None
        self.path = None
        self._finishing = False

    # ---------- 執行 ----------
    def start(self):
        self.started = time.time()
        for m in self.models:
            th = threading.Thread(target=self._run_model, args=(m,), daemon=True, name=f"test-{m}")
            self.threads.append(th)
            th.start()
        return self

    def stop(self):
        self.cancel.set()

    def wait(self, timeout=None):
        for th in self.threads:
            th.join(timeout)
        return self

    @property
    def done(self):
        return bool(self.threads) and all(st["finished"] for st in self.status.values())

    def _set(self, model, **kw):
        with self.lock:
            self.status[model].update(kw)

    def _run_model(self, model):
        try:
            with llm.thread_model(model, think_time=self.think_time):
                for t in self.plan:
                    if self.cancel.is_set():
                        break
                    label = f"{t['group']}：{t['cmd']}"
                    self._set(model, current=label)
                    try:
                        rows = run_item(model, t, self.seed,
                                        on_turn=lambda i, cmd, label=label: self._set(model, current=f"{label}（第 {i + 1} 句）"))
                    except Exception as exc:   # noqa: BLE001 — 一題出錯不要整個停掉
                        rows = [{"model": model, "kind": t["kind"], "group": t["group"], "id": t["id"], "cmd": t["cmd"],
                                 "ok": False, "format_ok": False, "latency_s": 0.0, "calls": 0, "got": "", "say": "",
                                 "expect": "", "error": f"{type(exc).__name__}: {str(exc)[:100]}"}]
                        self._set(model, error=rows[0]["error"])
                    with self.lock:
                        self.rows += rows
                        self.status[model]["done"] += 1
        finally:
            self._set(model, finished=True, current="")
            with self.lock:
                last = all(st["finished"] for st in self.status.values()) and not self._finishing
                self._finishing = self._finishing or last
            if last:
                self._finish()

    def _finish(self):
        self.ended = time.time()
        rec = {"id": self.id, "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
               "server": "離線 FakeLLM（只是示範流程）" if llm.STATE.use_fake else
               ("課程伺服器" if llm.on_course_server() else "自訂伺服器"),
               "models": self.models, "labels": {m: label_of(m) for m in self.models}, "levels": self.levels,
               "seed": self.seed, "cancelled": self.cancel.is_set(),
               "minutes": round((self.ended - self.started) / 60, 1), "summary": summarize(self.rows, self.models),
               "rows": list(self.rows)}
        if self.save_enabled:
            self.path = save_record(rec)
        self.record = rec                    # 最後才設：看到 record 就代表檔案已經存好了

    def snapshot(self):
        with self.lock:
            return {"models": self.models, "status": {m: dict(st) for m, st in self.status.items()},
                    "elapsed": time.time() - self.started if self.started else 0, "done": self.done,
                    "cancelled": self.cancel.is_set()}


# ---------- 紀錄 ----------
def save_record(rec, folder=None):
    folder = Path(folder) if folder else run_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{rec['id']}.json"
    path.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / f"{rec['id']}.csv").write_text(to_csv(rec), encoding="utf-8-sig")
    return path


def list_records(folder=None):
    """[(紀錄 id, 顯示文字), ...]，新的在前面。"""
    folder = Path(folder) if folder else run_dir()
    out = []
    for p in sorted(folder.glob("*.json"), reverse=True):
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        names = "、".join(rec.get("labels", {}).get(m, m) for m in rec.get("models", []))
        out.append((rec["id"], f"{rec.get('date', rec['id'])}｜{names}" + ("（中途停止）" if rec.get("cancelled") else "")))
    return out


def load_record(rec_id, folder=None):
    folder = Path(folder) if folder else run_dir()
    try:
        return json.loads((folder / f"{rec_id}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


CSV_FIELDS = ["model", "kind", "group", "id", "cmd", "ok", "expect", "got", "format_ok", "latency_s", "calls", "say",
              "error"]


def to_csv(rec):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["date", "label"] + CSV_FIELDS, extrasaction="ignore")
    w.writeheader()
    for r in rec["rows"]:
        w.writerow(dict(r, date=rec.get("date", ""), label=rec.get("labels", {}).get(r["model"], r["model"])))
    return buf.getvalue()


# ---------- 畫面 ----------
def _pct(v):
    return "—" if v is None else f"{v * 100:.0f}%"


def progress_html(snap):
    """測試進行中：每個模型一條進度條＋正在做哪一題。"""
    cards = []
    for i, m in enumerate(snap["models"]):
        st = snap["status"][m]
        pct = 100 * st["done"] / max(st["total"], 1)
        state = "✅ 完成" if st["finished"] else f"{st['done']}/{st['total']}"
        cur = html.escape(st["current"]) if st["current"] and not st["finished"] else ""
        err = f"<div class='bd-t-err'>⚠️ {html.escape(st['error'])}</div>" if st["error"] else ""
        cards.append(f"<div class='bd-t-model'><div class='bd-t-name'><span class='bd-t-dot' style='background:{SERIES[i % 3]}'>"
                     f"</span>{html.escape(label_of(m))}<span class='bd-t-state'>{state}</span></div>"
                     f"<div class='bd-t-bar'><div style='width:{pct:.0f}%'></div></div>"
                     f"<div class='bd-t-cur'>{cur or '&nbsp;'}</div>{err}</div>")
    mins, secs = divmod(int(snap["elapsed"]), 60)
    head = "⏹ 正在停下來……" if snap["cancelled"] and not snap["done"] else f"⏳ 測試中（已經 {mins} 分 {secs:02d} 秒）"
    return (f"<div class='bd-test'><div class='bd-t-head'>{head}</div>{''.join(cards)}"
            "<div class='bd-muted'>三個模型同時在背景跑，沒有 3D 畫面。可以先關掉這個面板去玩，回來再看。</div></div>")


def chart_svg(rec):
    """分組長條圖：x 軸是三個指標，每組三條（三個模型）。白底、可以直接存成圖片。"""
    models, summ = rec["models"], rec["summary"]
    W, H, left, right, top, bottom = 720, 410, 56, 20, 108, 56
    plot_w, plot_h = W - left - right, H - top - bottom
    gw = plot_w / len(METRICS)
    bw, gap = 24, 10           # 長條最寬 24px；中間留空，數字標籤才不會擠在一起
    out = [f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {W} {H}' width='{W}' height='{H}' "
           "font-family='-apple-system,BlinkMacSystemFont,\"PingFang TC\",\"Microsoft JhengHei\",\"Noto Sans TC\",sans-serif' "
           f"role='img' aria-label='三個模型的測試結果'><rect width='{W}' height='{H}' fill='#ffffff'/>",
           f"<text x='{left}' y='30' font-size='20' font-weight='700' fill='#191919'>笨笨掃地機｜AI 模型測試</text>",
           f"<text x='{left}' y='52' font-size='13' fill='#666666'>{html.escape(rec.get('date', ''))}｜"
           f"{html.escape(rec.get('server', ''))}｜越高越好</text>"]
    lx = left
    for i, m in enumerate(models):          # 圖例（兩個以上的系列一定要有）
        name = html.escape(label_of(m))
        out.append(f"<rect x='{lx}' y='64' width='12' height='12' rx='3' fill='{SERIES[i % 3]}'/>"
                   f"<text x='{lx + 18}' y='75' font-size='13' fill='#191919'>{name}</text>")
        lx += 40 + 8 * len(label_of(m))
    for v in (0, 0.5, 1):                   # 淡淡的格線
        y = top + plot_h * (1 - v)
        out.append(f"<line x1='{left}' x2='{W - right}' y1='{y:.1f}' y2='{y:.1f}' stroke='#e5e5e5' stroke-width='1'/>"
                   f"<text x='{left - 8}' y='{y + 4:.1f}' font-size='12' fill='#666666' text-anchor='end'>{int(v * 100)}%</text>")
    n = len(models)
    for gi, (key, name, tip) in enumerate(METRICS):
        cx = left + gw * (gi + 0.5)
        x0 = cx - (n * bw + (n - 1) * gap) / 2
        for i, m in enumerate(models):
            v = summ[m].get(key)
            x = x0 + i * (bw + gap)
            if v is not None:
                h = max(plot_h * v, 0.0)
                y = top + plot_h - h
                r = min(4, h)
                path = (f"M{x:.1f},{top + plot_h:.1f} V{y + r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} "
                        f"H{x + bw - r:.1f} Q{x + bw:.1f},{y:.1f} {x + bw:.1f},{y + r:.1f} V{top + plot_h:.1f} Z")
                count = summ[m].get(key + "_n", 0)
                out.append(f"<path d='{path}' fill='{SERIES[i % 3]}'><title>{html.escape(label_of(m))}｜{name} "
                           f"{_pct(v)}（{count} 題）</title></path>")
            out.append(f"<text x='{x + bw / 2:.1f}' y='{top + plot_h - (plot_h * (v or 0)) - 6:.1f}' font-size='11' "
                       f"fill='#191919' text-anchor='middle'>{_pct(v)}</text>")
        out.append(f"<text x='{cx:.1f}' y='{H - bottom + 24}' font-size='15' font-weight='700' fill='#191919' "
                   f"text-anchor='middle'>{name}</text>")
    out.append(f"<line x1='{left}' x2='{W - right}' y1='{top + plot_h}' y2='{top + plot_h}' stroke='#bdbdbd' stroke-width='1'/>")
    out.append("</svg>")
    return "".join(out)


def result_html(rec, show_controls=True):
    """測試結果：長條圖＋表格（三個指標、延遲、格式）＋存圖片／下載 CSV。"""
    if not rec:
        return "<div class='bd-test'><div class='bd-muted'>還沒有測試紀錄。按「▶ 開始測試」跑第一次（約 5–10 分鐘）。</div></div>"
    models, summ = rec["models"], rec["summary"]
    head = "".join(f"<th><span class='bd-t-dot' style='background:{SERIES[i % 3]}'></span>{html.escape(label_of(m))}</th>"
                   for i, m in enumerate(models))
    rows = []
    for key, name, tip in METRICS:
        vals = [summ[m].get(key) for m in models]
        ok = [v for v in vals if v is not None]
        best = max(ok) if len(ok) > 1 else None
        cells = "".join(f"<td{' class=bd-best' if v is not None and v == best else ''}>{_pct(v)}"
                        f"<div class='bd-tip'>{summ[m].get(key + '_n', 0)} 題</div></td>" for m, v in zip(models, vals))
        rows.append(f"<tr><th>{name}<div class='bd-tip'>{html.escape(tip)}</div></th>{cells}</tr>")
    def sec(v):
        return "—" if v is None else f"{v:.2f} 秒"
    lat = "".join(f"<td>{sec(summ[m].get('latency'))}</td>" for m in models)
    fmt = "".join(f"<td>{_pct(summ[m].get('format'))}</td>" for m in models)
    rows.append(f"<tr class='bd-t-extra'><th>平均延遲<div class='bd-tip'>每句話從送出到回覆（不算分）</div></th>{lat}</tr>")
    rows.append(f"<tr class='bd-t-extra'><th>格式正確率<div class='bd-tip'>第一次就是合法 JSON（不算分）</div></th>{fmt}</tr>")
    note = "（中途停止，只有做完的題目）" if rec.get("cancelled") else ""
    btns = ""
    if show_controls:
        csv_href = "data:text/csv;charset=utf-8," + urllib.parse.quote("﻿" + to_csv(rec))
        btns = (f"<div class='bd-t-btns'><button class='bd-cardbtn bd-cardbtn-go' data-act='save-chart' "
                f"data-name='bendan_test_{rec['id']}.png'>💾 存成圖片</button>"
                f"<a class='bd-cardbtn' download='bendan_test_{rec['id']}.csv' href='{csv_href}'>⬇️ 下載 CSV</a></div>")
    return (f"<div class='bd-test'><div class='bd-chart'>{chart_svg(rec)}</div>{btns}"
            f"<div class='bd-bench'><table><tr><th></th>{head}</tr>{''.join(rows)}</table></div>"
            f"<div class='bd-benchmeta'>{html.escape(rec.get('date', ''))}｜{html.escape(rec.get('server', ''))}｜"
            f"花了 {rec.get('minutes', 0)} 分鐘｜關卡 {rec['levels'][0]}–{rec['levels'][-1]}｜seed {rec.get('seed')}{note}<br>"
            "純能力設定：正經人設、沒有恍神、沒有提示詞池、沒有突發事件、護欄關閉。每項題數不多，差幾個百分點只能看趨勢。</div></div>")
