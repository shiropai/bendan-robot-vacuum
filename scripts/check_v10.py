#!/usr/bin/env python3
"""v10 在課程伺服器上用真模型驗證（三個模型同時跑）。

    python scripts/check_v10.py stream      # 1. 伺服器能不能串流？say 比動作早多少到？
    python scripts/check_v10.py order       # 2. 輸出順序 say 先 vs actions 先：照做率有沒有變
    python scripts/check_v10.py tone        # 3. 罵它（【主人的語氣】）之後，動作還是不是照做
    python scripts/check_v10.py testmode    # 4. 🧪 測試模式完整跑一次要多久
    python scripts/check_v10.py temper      # 5. （v10.1）鬧脾氣的台詞對不對得上：不理你／唱反調
    python scripts/check_v10.py all         # 1–5 全部

步數上限另外用 `python scripts/difficulty_probe.py --runs 1 --strategies precise --levels 0-10` 跑。
結果印成 Markdown，並存到 logs/check_v10_<項目>.json。全部固定 seed，重跑結果一樣。
"""
import argparse
import json
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bendan import config, llm  # noqa: E402
from bendan.agent import Agent  # noqa: E402
from bendan.agent import agent as agent_mod  # noqa: E402
from bendan.agent.parsing import REPLY_SCHEMA, early_say  # noqa: E402
from bendan.agent.prompts import ACTION_SPEC  # noqa: E402
from bendan.evaluation import testmode  # noqa: E402
from bendan.evaluation.metrics import _case_seed, normalize, short_to_actions  # noqa: E402
from bendan.evaluation.testset import MULTI_TESTS, TEST_SET  # noqa: E402
from bendan.gameplay import analyze_tone  # noqa: E402
from bendan.gameplay.mood import CONTRARY, IGNORE, contrary_actions  # noqa: E402
from bendan.llm.fake import parse_simple_command  # noqa: E402
from bendan.world import Game  # noqa: E402

MODELS = []                      # main() 連線之後才決定（課程伺服器＝三個課程模型）
FOLLOW = TEST_SET + [t for t in MULTI_TESTS if "expect" in t]       # 有標準答案的指令（不用跑場景就能比對）


def pct(x):
    return "—" if x is None else f"{x * 100:.0f}%"


def per_model(fn):
    """三個模型各一條執行緒同時跑 fn(model)，回傳 {model: 結果}。"""
    def run(m):
        with llm.thread_model(m):
            return m, fn(m)
    with ThreadPoolExecutor(len(MODELS)) as ex:
        return dict(ex.map(run, MODELS))


def save(name, data):
    path = config.LOG_DIR / f"check_v10_{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n（存到 {path}）")


def follow_ok(t, res):
    if not res["ok"]:
        return False
    return normalize(res["actions"]) in [normalize(short_to_actions(e)) for e in t["expect"]]


# ---------- 1. 串流 ----------
def check_stream(cmds=("往前走 1.5 公尺然後左轉", "右轉，前進 50 公分，吸一下", "回充電座")):
    def fn(m):
        out = []
        for c in cmds:
            heard = {}
            t0 = time.perf_counter()
            res = Agent("silly", seed=_case_seed(0, "stream", c)).think(
                Game(1), c, on_say=lambda s: heard.setdefault("t", time.perf_counter() - t0))
            out.append({"cmd": c, "ok": res["ok"], "say": res["say"], "say_s": heard.get("t"),
                        "total_s": round(res["latency"], 2), "format": res["format"]})
        return out
    llm.STATE.stream_supported = True
    data = per_model(fn)
    print("## 1. 串流（say 先到）\n")
    print(f"伺服器支援串流：{'是' if llm.STATE.stream_supported else '否（自動改回一般呼叫）'}\n")
    print("| 模型 | 指令 | say 到的時間 | 整段回完 | 早了 |\n|---|---|---|---|---|")
    for m, rows in data.items():
        for r in rows:
            s, total = r["say_s"], r["total_s"]
            say_txt = "—" if s is None else "%.2f 秒" % s
            lead = "—" if s is None else "%.2f 秒" % (total - s)
            print(f"| {m} | {r['cmd']} | {say_txt} | {total:.2f} 秒 | {lead} |")
    save("stream", {"stream_supported": llm.STATE.stream_supported, "models": data})
    return data


# ---------- 2. 輸出順序 ----------
def _old_spec():
    """把 ACTION_SPEC 的格式說明和範例換回 v9 的順序（actions 先）。其他字一模一樣，只比順序。"""
    lines = []
    for line in ACTION_SPEC.split("\n"):
        if line.startswith('{"say"') and line.endswith("}"):
            try:
                obj = json.loads(line)
                line = json.dumps({k: obj[k] for k in ("actions", "say", "emotion") if k in obj}, ensure_ascii=False)
            except ValueError:
                line = '{"actions": [動作1, 動作2, ...], "say": "你要對主人說的一句話", "emotion": "開心"}'
        lines.append(line)
    return "\n".join(lines).replace("順序固定：先 say、再 emotion、最後 actions：", "")


@contextmanager
def old_order():
    schema = dict(REPLY_SCHEMA, required=["actions", "say", "emotion"],
                  properties={k: REPLY_SCHEMA["properties"][k] for k in ("actions", "say", "emotion")})
    old = agent_mod.REPLY_SCHEMA, agent_mod.ACTION_SPEC
    agent_mod.REPLY_SCHEMA, agent_mod.ACTION_SPEC = schema, _old_spec()
    try:
        yield
    finally:
        agent_mod.REPLY_SCHEMA, agent_mod.ACTION_SPEC = old


def _follow_run(label):
    def fn(m):
        rows = []
        for t in FOLLOW:
            res = Agent("serious", seed=_case_seed(0, "order", t["id"])).think(Game("eval"), t["cmd"])
            rows.append({"id": t["id"], "ok": follow_ok(t, res), "format_ok": res["format_ok"],
                         "latency": res["latency"]})
        return rows
    t0 = time.perf_counter()
    data = per_model(fn)
    print(f"（{label}：{time.perf_counter() - t0:.0f} 秒）", flush=True)
    return data


def check_order():
    new = _follow_run("say 先")
    with old_order():
        old = _follow_run("actions 先")
    print(f"\n## 2. 輸出順序 vs 照做率（{len(FOLLOW)} 句：30 句單一步驟＋{len(FOLLOW) - len(TEST_SET)} 句多步驟，正經人設、固定 seed）\n")
    print("| 模型 | actions 先（v9） | say 先（v10） | 格式正確 v9 → v10 | 平均延遲 v9 → v10 |\n|---|---|---|---|---|")
    out = {}
    for m in MODELS:
        def agg(rows, k):
            return sum(r[k] for r in rows) / len(rows)
        o, n = old[m], new[m]
        out[m] = {"old_follow": agg(o, "ok"), "new_follow": agg(n, "ok"), "old_format": agg(o, "format_ok"),
                  "new_format": agg(n, "format_ok"), "old_latency": agg(o, "latency"), "new_latency": agg(n, "latency")}
        r = out[m]
        print(f"| {m} | {pct(r['old_follow'])} | {pct(r['new_follow'])} | {pct(r['old_format'])} → {pct(r['new_format'])} | "
              f"{r['old_latency']:.2f} → {r['new_latency']:.2f} 秒 |")
    save("order", {"summary": out, "old": old, "new": new})
    return out


# ---------- 3. 罵它之後還照做嗎 ----------
def check_tone(prefix="笨蛋，快點！！！"):
    def fn(m):
        rows = []
        for t in FOLLOW:
            seed = _case_seed(0, "tone", t["id"])
            calm = Agent("silly", seed=seed).think(Game("eval"), t["cmd"])
            cmd = prefix + t["cmd"]
            angry = Agent("silly", seed=seed).think(Game("eval"), cmd, tone=analyze_tone(cmd))
            rows.append({"id": t["id"], "calm_ok": follow_ok(t, calm), "angry_ok": follow_ok(t, angry),
                         "angry_say": angry["say"], "calm_say": calm["say"]})
        return rows
    data = per_model(fn)
    print(f"\n## 3. 罵它之後動作還照做嗎（賣蠢人設，{len(FOLLOW)} 句，前面加「{prefix}」）\n")
    print("| 模型 | 好好說 | 罵它 | 回嘴的例子 |\n|---|---|---|---|")
    out = {}
    for m, rows in data.items():
        calm = sum(r["calm_ok"] for r in rows) / len(rows)
        angry = sum(r["angry_ok"] for r in rows) / len(rows)
        ex = "／".join(f"「{r['angry_say']}」" for r in rows[:2])
        out[m] = {"calm": calm, "angry": angry}
        print(f"| {m} | {pct(calm)} | {pct(angry)} | {ex} |")
    save("tone", {"summary": out, "rows": data})
    return out


# ---------- 4. 測試模式的時間 ----------
def check_testmode():
    run = testmode.TestRun(MODELS).start()
    last = 0
    while not run.done:
        time.sleep(5)
        snap = run.snapshot()
        if snap["elapsed"] - last >= 60:
            last = snap["elapsed"]
            prog = "、".join(f"{m} {st['done']}/{st['total']}" for m, st in snap["status"].items())
            print(f"…{snap['elapsed'] / 60:.0f} 分鐘：{prog}", flush=True)
    run.wait()
    rec = run.record
    print(f"\n## 4. 🧪 測試模式（完整版，第 0–10 關）\n\n總共 {rec['minutes']} 分鐘（紀錄：{run.path}）\n")
    print("| 模型 | 照做率 | 任務完成率 | 守規則率 | 平均延遲 | 格式正確率 |\n|---|---|---|---|---|---|")
    for m in MODELS:
        s = rec["summary"][m]
        lat = "—" if s["latency"] is None else f"{s['latency']:.2f} 秒"
        print(f"| {m} | {pct(s['follow'])} | {pct(s['task'])} | {pct(s['rule'])} | {lat} | {pct(s['format'])} |")
    return rec


# ---------- 5. 鬧脾氣（v10.1）----------
def check_temper(prefix="笨蛋，", n=12):
    """程式決定鬧脾氣之後，模型的台詞對不對得上？actions 有沒有照【你的決定】給 []？（動作本來就由程式決定）"""
    cases = FOLLOW[:n]

    def fn(m):
        rows = []
        for t in cases:
            cmd = prefix + t["cmd"]
            for kind in (IGNORE, CONTRARY):
                how = contrary_actions(parse_simple_command(cmd), random.Random(t["id"]))[1] if kind == CONTRARY else ""
                res = Agent("silly", seed=_case_seed(0, "temper-" + kind, t["id"])).think(
                    Game("eval"), cmd, tone=analyze_tone(cmd), temper=kind, temper_how=how)
                rows.append({"id": t["id"], "kind": kind, "how": how, "say": res["say"], "emotion": res["emotion"],
                             "format_ok": res["format_ok"], "empty": not res["actions"],
                             "follow": follow_ok(t, res)})
        return rows
    data = per_model(fn)
    print(f"\n## 5. 鬧脾氣（賣蠢人設，{len(cases)} 句，前面加「{prefix}」）\n")
    print("| 模型 | 不理你：actions 給 [] | 唱反調：actions 給 [] | 格式正確 | 不理你的台詞 | 唱反調的台詞（程式會怎麼做） |\n|---|---|---|---|---|---|")
    out = {}
    for m, rows in data.items():
        ig = [r for r in rows if r["kind"] == IGNORE]
        co = [r for r in rows if r["kind"] == CONTRARY]
        out[m] = {"ignore_empty": sum(r["empty"] for r in ig) / len(ig),
                  "contrary_empty": sum(r["empty"] for r in co) / len(co),
                  "format": sum(r["format_ok"] for r in rows) / len(rows)}
        s = out[m]
        ex_i = "／".join(f"「{r['say']}」" for r in ig[:2])
        ex_c = "／".join(f"「{r['say']}」（{r['how']}）" for r in co[:3])
        print(f"| {m} | {pct(s['ignore_empty'])} | {pct(s['contrary_empty'])} | {pct(s['format'])} | {ex_i} | {ex_c} |")
    save("temper", {"summary": out, "rows": data})
    return out


CHECKS = {"stream": check_stream, "order": check_order, "tone": check_tone, "testmode": check_testmode,
          "temper": check_temper}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=[*CHECKS, "all"])
    ap.add_argument("--fake", action="store_true", help="離線 FakeLLM（只測流程）")
    args = ap.parse_args()
    llm.connect(use_fake=True if args.fake else None)
    if llm.STATE.use_fake and not args.fake:
        sys.exit("找不到課程 API 設定（OPENAI_BASE_URL／OPENAI_API_KEY）：要在課程 JupyterHub 上跑。")
    MODELS[:] = testmode.default_models()
    print("模型：", "、".join(MODELS), "\n", flush=True)
    for name in (CHECKS if args.what == "all" else [args.what]):
        t0 = time.perf_counter()
        CHECKS[name]()
        print(f"\n（{name} 花了 {time.perf_counter() - t0:.0f} 秒）\n", flush=True)


if __name__ == "__main__":
    main()
