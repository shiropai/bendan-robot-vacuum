"""腳本玩家：用固定的方式下指令，拿來測「模型能不能把關卡玩完」（任務完成率、難度曲線）。

- lazy（偷懶玩家）：一直說「請去吸最近的灰塵」，完全靠 AI 自己找路。
- precise（精準玩家）：看整張地圖算好最短路線，講「請往前走1.5公尺，右轉，往前走1公尺，吸」這種精確指令，
  並照關卡「一次記得幾個動作」拆句。停電關它也看得到整張地圖 → 是「理想玩家」的上限，真人只會更難。
兩種玩家都會在灰塵清完時說「請回充電座」（有電量的自訂關卡，看到低電量警告也會回去）。

以前放在 `scripts/difficulty_probe.py`；v10 的 🧪 測試模式也要用，所以搬進套件。
"""
from ..agent.perception import path_to_actions
from ..world.units import fmt_len

OP_TEXT = {"turn_left": "左轉", "turn_right": "右轉", "suck": "吸"}


def op_text(a):
    return f"往前走{fmt_len(a['n']).replace(' ', '')}" if a["op"] == "forward" else OP_TEXT[a["op"]]


def lazy_command(s):
    g = s.game
    if not g.dirt or g.low_battery:
        return "請回充電座"
    return "請去吸最近的灰塵"


def precise_command(s):
    g = s.game
    if not g.dirt or g.low_battery:
        return "請回充電座"
    best = None
    for d in g.dirt:
        if g.in_forbidden(d):
            continue
        path = g.find_route(g.pos, g.facing, d)
        if path and (best is None or len(path) < len(best)):
            best = path
    if best is None:
        return "請回充電座"
    ops = path_to_actions(best, g.facing) + [{"op": "suck"}]
    ops = ops[:min(g.cfg.get("max_plan") or 8, 8)]       # 真人一句話也不會講超過 8 個動作
    return "請" + "，".join(op_text(a) for a in ops)


STRATEGIES = {"lazy": lazy_command, "precise": precise_command}


def drive(session, command, max_ticks=2000):
    """一個完整回合（同 ui.run_turn，但不畫圖、不等動畫）。回傳 LLM 回覆（本地處理的指令回傳 None）。"""
    pre = session.preprocess(command)
    res = None
    if not pre["handled"]:
        res = session.think(command, None, pre["refuse"])
        session.apply(command, res)
    for _ in range(max_ticks):
        if not session.busy():
            break
        session.tick()
    while (fb := session.pop_feedback()):
        fres = session.think(fb["command"], fb)
        session.apply(fb["command"], fres, kind="feedback", depth=fb["depth"])
        for _ in range(max_ticks):
            if not session.busy():
                break
            session.tick()
    return res


def play_level(session, strategy="precise", cap=30, on_turn=None):
    """讓腳本玩家把 session 這一關玩到結束（或講滿 cap 句）。on_turn(第幾句, 指令, 回覆) 每句呼叫一次。"""
    pick = STRATEGIES[strategy]
    for i in range(cap):
        if session.game.over:
            break
        cmd = pick(session)
        res = drive(session, cmd)
        if on_turn:
            on_turn(i, cmd, res)
    return session.game.cleared
