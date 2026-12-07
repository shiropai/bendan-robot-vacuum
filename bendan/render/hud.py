"""HUD：對話框、指令紀錄、量表（受損／步數）、朝向、難度標籤、分數、事件列表、結算卡片（HTML）。

文字模式用 `hud_html()`（全部疊在一起）；遊戲視窗把它拆成 `bubble_html` / `history_html` / `side_html` 三塊。
"""
import html
import unicodedata

from ..gameplay.scoring import stars_text
from ..world.constants import QUIET_EVENTS
from ..world.levels import level_title

EVENT_ICON = {"collision": "💥", "lego": "🧱", "tangled": "🔌", "jammed": "🧦", "sucked_cat": "🐱", "sucked_dog": "🐶",
              "entered_forbidden": "🚫", "cleaned": "✨", "level_clear": "🎉", "docked": "🔋", "charged": "⚡",
              "navigating": "🧭", "stopped": "✋", "suck_empty": "💨", "no_path": "❓", "rule": "📝", "smeared": "💩",
              "slip": "💦", "suck_water": "⚡", "low_battery": "🪫", "out_of_battery": "🪫", "spill": "🧃",
              "dog_poop": "💩", "doorbell": "🔔", "pet_moved": "🐾", "tone": "🗣️", "slow": "🐢",
              "refused": "🙅", "dazed": "😵", "level_fail": "💀", "level_result": "🏁",
              "achievement": "🏅", "guardrail": "🛡️", "quirk": "🙃", "forgot": "🧠",
              "leak": "💧", "voice": "🎤", "shout": "📢",
              "damaged": "💨", "exploded": "💥", "fell": "🕳️", "rescued": "🙌", "banana": "🍌", "banana_drop": "🍌",
              "sucked_bad": "🤢", "quake": "🌏", "roach": "🪳", "caught_roach": "🪳", "cat_ride": "🐱", "cat_off": "🐱",
              "toolbox": "🔧", "toolbox_drop": "🔧", "repaired": "🔧", "bonus": "🎁", "popcorn": "🍿", "coin": "💰",
              "dock_repair": "🔧"}


def event_line(e):
    """事件文字前面加圖示；訊息本身已經以 emoji 開頭就不重複加。"""
    msg = e["msg"]
    if msg and unicodedata.category(msg[0]) == "So":
        return msg
    return f"{EVENT_ICON.get(e['type'], '•')} {msg}"


EMOTION_ICON = {"開心": "😄", "普通": "🙂", "委屈": "🥺", "生氣": "😠", "得意": "😎", "害怕": "😱"}
CHIP_CSS = ("display:inline-block;background:#f1f3f5;border:1px solid #dee2e6;border-radius:12px;padding:0 8px;"
            "margin:0 4px 2px 0;font-size:12px")
TAG_CSS = "background:#e9f5ee;color:#2a7a52;border-radius:8px;padding:0 6px;font-size:11px"
FLAG_CSS = "background:#fff0e6;color:#b5451b;border-radius:8px;padding:0 6px;font-size:11px;margin-left:4px"


def _bar(label, pct, color, text):
    pct = max(0, min(100, pct))
    return (f"<div style='display:flex;align-items:center;gap:6px;font-size:12px;margin:2px 0'>"
            f"<span style='width:64px'>{label}</span>"
            f"<div style='flex:1;background:#eee;border-radius:6px;height:12px;overflow:hidden;max-width:260px'>"
            f"<div style='width:{pct:.0f}%;background:{color};height:100%'></div></div>"
            f"<span style='min-width:120px'>{html.escape(text)}</span></div>")


def _battery_color(p):
    return "#2a9d8f" if p >= 50 else "#f4a261" if p >= 25 else "#e63946"


def meters_html(session):
    """量表（v10）：受損程度、剩下的步數（有電量的關卡才加電量條）。"""
    from ..world.constants import DAMAGE_STAGES, MAX_DAMAGE
    g = session.game
    rows = []
    if g.has_battery:
        rows.append(_bar("🔋 電量", g.battery_pct, _battery_color(g.battery_pct), f"{g.battery_pct:.0f}%"))
    dmg = min(g.damage, MAX_DAMAGE)
    label = "完好" if dmg <= 0 else ("爆炸了" if dmg >= MAX_DAMAGE else f"{DAMAGE_STAGES[dmg][0]} {dmg}/{MAX_DAMAGE - 1}")
    rows.append(_bar("🛠️ 受損", 100 * dmg / (MAX_DAMAGE - 1), _battery_color(100 - 100 * dmg / (MAX_DAMAGE - 1)), label))
    if g.step_limit:
        left = g.steps_left
        rows.append(_bar("👣 步數", 100 * left / g.step_limit, _battery_color(100 * left / g.step_limit),
                         f"剩 {left} / {g.step_limit} 步"))
    return "".join(rows)


def star_checks_html(r):
    """結算的三個星星條件：✔ 全部吸完 ✔ 沒有受損 ✘ 步數用不到一半。"""
    items = []
    for key, label, ok in r.get("star_checks", []):
        extra = f"（{r['steps']}/{r['step_limit']} 步）" if key == "fast" and r.get("step_limit") else ""
        items.append(f"<span class='bd-star {'bd-star-ok' if ok else 'bd-star-no'}'>{'⭐' if ok else '☆'} "
                     f"{html.escape(label)}{extra}</span>")
    return f"<div class='bd-res-stars-why'>{''.join(items)}</div>" if items else ""


def result_html(session):
    r = session.result
    if not r or not session.gameplay:
        return ""
    ok = r["cleared"]
    color = "#2a9d8f" if ok else "#d62828"
    title = "🎉 過關！" if ok else "💀 失敗"
    rows = "".join(f"<tr><td>{html.escape(k)}</td><td style='text-align:right'>{v:+d}</td></tr>"
                   for k, v in r["breakdown"].items() if v != 0)
    par = f" / 標準 {r['par']} 句" if r.get("par") else ""
    ach = "".join(f"<div>🏅 <b>{html.escape(a['icon'] + ' ' + a['name'])}</b>：{html.escape(a['desc'])}</div>"
                  for a in session.new_achievements)
    quote = f"<div style='margin-top:6px;color:#555'>本關金句：「{html.escape(r['quote'])}」</div>" if r.get("quote") else ""
    nxt = ""
    if ok and isinstance(r["level"], int):
        nxt = "<div style='margin-top:6px'>👉 輸入 <code>/next</code> 挑戰下一關，或 <code>/reset</code> 重玩拿更多星星。</div>"
    elif not ok:
        nxt = "<div style='margin-top:6px'>👉 輸入 <code>/reset</code> 再試一次。一次少講幾個動作、看到不對就喊「停」。</div>"
    return (f"<div style='border:3px solid {color};border-radius:12px;padding:10px 14px;margin-top:6px;max-width:460px'>"
            f"<div style='font-size:20px;font-weight:bold;color:{color}'>{title} "
            f"<span style='font-size:22px'>{stars_text(r['stars'])}</span></div>"
            f"<div style='font-size:15px;margin:4px 0'>總分 <b>{r['score']}</b>｜指令 {r['n_commands']} 句{par}</div>"
            f"{star_checks_html(r)}"
            f"<table style='font-size:12px;border-collapse:collapse'>{rows}</table>{quote}{ach}{nxt}</div>")


def bubble_html(session, say="", thinking=False):
    """笨笨的對話框。"""
    emo = EMOTION_ICON.get(session.emotion, "🤖") if session.mode == "silly" else "🤖"
    text = ("<span class='bd-thinking'>🤔 笨笨思考中<i>.</i><i>.</i><i>.</i></span>"
            "<span style='color:#888;font-size:12px'>（它可能還在執行上一串動作，急的話按「停！」）</span>"
            if thinking else html.escape(say or "……"))
    return ("<div class='bd-bubble' style='background:#fff8e1;border:2px solid #f4a261;border-radius:14px;"
            f"padding:8px 12px;margin:4px 0;font-size:15px;color:#222'><b>{emo} 笨笨：</b>{text}</div>")


def history_html(session, limit=8):
    """指令紀錄（最新的在最上面）：你說了什麼 → 笨笨回什麼、做了什麼 → 結果。"""
    rows = []
    for h in reversed(session.history[-limit:]):
        who = {"feedback": "↳ 笨笨回報", "local": "🔘 按鈕", "stop": "✋"}.get(h["kind"], "🧑 你")
        num = f"#{h['no']}" if h["kind"] != "feedback" else ""
        tone = f"<span style='{TAG_CSS}'>{html.escape(h['tone'])}</span>" if h.get("tone") else ""
        cmd = "" if h["kind"] == "feedback" else (
            f"<b data-cmd='{html.escape(h['cmd'], quote=True)}' title='點一下放回輸入框'>{html.escape(h['cmd'])}</b>"
            if h["kind"] == "command" else f"<b>{html.escape(h['cmd'])}</b>")
        flags = "".join(f"<span style='{FLAG_CSS}'>{html.escape(f)}</span>" for f in h.get("flags", []))
        say = f"🤖「{html.escape(h['say'])}」" if h.get("say") else "🤖"
        plan = f" → <span style='color:#555'>{html.escape(h['plan'])}</span>" if h.get("plan") else ""
        if h.get("done"):
            res = "；".join(event_line(e) for e in h.get("result", [])) or "✔️ 順利完成"
        else:
            res = "⏳ 執行中……"
        rows.append(f"<div style='border-bottom:1px dashed #eadfc8;padding:3px 0'><div><span style='color:#999'>{num}</span> {who} {cmd} {tone}</div>"
                    f"<div style='margin-left:14px'>{say}{plan} {flags}</div>"
                    f"<div style='margin-left:14px;color:#666'>{html.escape(res)}</div></div>")
    body = "".join(rows) or "<div style='color:#999'>還沒有指令。在上面的輸入框跟笨笨說話吧！</div>"
    return ("<div class='bd-history' style='font-size:13px;border:1px solid #e3d5b8;border-radius:10px;"
            "padding:6px 10px;background:#fffdf7;max-height:260px;overflow-y:auto;color:#222'>"
            f"<div style='font-weight:bold;margin-bottom:2px'>📜 指令紀錄</div>{body}</div>")


def modifiers_html(session):
    mods = session.modifiers()
    if not mods:
        return ""
    chips = "".join(f"<span style='{CHIP_CSS}'>{icon} {html.escape(text)}</span>" for icon, text in mods)
    return f"<div class='bd-chips' style='margin:4px 0;line-height:1.9'>{chips}</div>"


def facing_html(session):
    from .board import facing_text
    return (f"<div style='font-size:14px;margin:4px 0;font-weight:bold;color:#7a4b00'>🧭 "
            f"{html.escape(facing_text(session.game))}</div>")


def status_line(session):
    g = session.game
    mode = "賣蠢模式" if session.mode == "silly" else "正經模式"
    cmd = f"指令 {session.n_commands}"
    if g.cfg.get("par"):
        cmd += f"（標準 {g.cfg['par']}）"
    if session.commands_left() is not None:
        cmd += f"｜<b style='color:#d62828'>剩 {session.commands_left()} 句</b>"
    score = f"<b>分數 {session.score.score}</b>｜" if session.gameplay else ""
    steps = f"｜⏱️ 剩 {g.steps_left} 步" if g.step_limit else ""
    return (f"<div style='font-size:13px;color:#444;margin-top:4px'>{html.escape(level_title(g.level_id))}｜{mode}｜"
            f"{score}灰塵剩 {len(g.dirt)}｜{cmd}{steps}｜違規 {g.violations}</div>")


def events_html(events, n=6):
    shown = [e for e in events if e["type"] not in QUIET_EVENTS][-n:]
    items = "".join(f"<li>{html.escape(event_line(e))}</li>" for e in shown)
    return f"<ul style='font-size:13px;margin:4px 0;padding-left:20px'>{items}</ul>" if items else ""


def tip_html(session):
    g = session.game
    out = ""
    if session.n_commands == 0 and g.cfg.get("new"):
        out += (f"<div style='font-size:13px;background:#eef6ff;border-left:4px solid #3a86ff;padding:4px 8px;"
                f"margin:4px 0'>🆕 <b>本關新機制</b>：{html.escape(g.cfg['new'])}</div>")
    if session.n_commands == 0 and g.cfg.get("tip"):
        out += f"<div style='font-size:12px;color:#777'>💡 {html.escape(g.cfg['tip'])}</div>"
    return out


def side_html(session, events=()):
    """遊戲視窗右側面板：朝向、量表、狀態、難度標籤、事件、結算。"""
    return ("<div style='font-family:sans-serif;color:#222'>"
            f"{facing_html(session)}{meters_html(session)}{status_line(session)}{modifiers_html(session)}"
            f"{tip_html(session)}{events_html(events)}{result_html(session)}</div>")


def hud_html(session, say="", events=(), thinking=False):
    """文字模式：對話框 → 指令紀錄（在對話框下面）→ 朝向／量表／狀態 → 事件 → 結算。"""
    return ("<div style='font-family:sans-serif;max-width:760px;color:#222'>"
            f"{bubble_html(session, say, thinking)}{history_html(session, limit=5)}"
            f"{facing_html(session)}{meters_html(session)}{status_line(session)}{modifiers_html(session)}"
            f"{tip_html(session)}{events_html(events)}{result_html(session)}</div>")


def levels_html(progress):
    """選關畫面：每關的星星、最佳分數、是否解鎖。"""
    from ..world.levels import CAMPAIGN, get_level
    rows = []
    for lid in CAMPAIGN + ["daily"]:
        cfg = get_level(lid)
        entry = progress.level(lid)
        lock = "" if progress.is_unlocked(lid) else "🔒 "
        best = f"{entry.get('best_score', 0)} 分" if entry.get("clears") else "—"
        rows.append(f"<tr><td>{lock}{html.escape(level_title(lid))}</td><td>{stars_text(entry.get('stars', 0))}</td>"
                    f"<td>{best}</td><td style='color:#666;font-size:12px'>{html.escape(cfg['intro'][:40])}…</td></tr>")
    return ("<table style='font-family:sans-serif;font-size:13px'>"
            "<tr><th>關卡</th><th>星星</th><th>最佳</th><th>說明</th></tr>" + "".join(rows) + "</table>"
            f"<div style='font-family:sans-serif;font-size:13px'>總星數：{progress.total_stars}</div>")


def difficulty_html():
    """難度曲線一覽：每一關新增的機制與難度參數。"""
    from ..world import Game
    from ..world.levels import CAMPAIGN
    rows = []
    for lid in CAMPAIGN:
        g = Game(lid)
        c = g.cfg
        q = (c.get("quirks") or {}).get("chance", 0)
        cells = [level_title(lid), f"{q:.0%}" if q else "—",
                 "❌ 要指路" if c.get("route_hints", True) is False else "✅",
                 str(c.get("max_plan") or "—"), str(g.step_limit or "—"),
                 f"{c['command_cost']} 步" if c.get("command_cost") else "—", c.get("new", "教學關")]
        rows.append("<tr>" + "".join(f"<td>{html.escape(x)}</td>" for x in cells) + "</tr>")
    head = "".join(f"<th>{h}</th>" for h in ["關卡", "恍神率", "自動導航", "一次記得", "步數上限", "每句話花", "新機制"])
    return ("<table style='font-family:sans-serif;font-size:12px;border-collapse:collapse'>"
            f"<tr>{head}</tr>{''.join(rows)}</table>"
            "<div style='font-family:sans-serif;font-size:12px;color:#666'>星星：全部吸完、沒有受損、步數用不到一半，"
            "各一顆。</div>")


def achievements_html(progress):
    from ..gameplay.achievements import ACHIEVEMENTS
    got = progress.unlocked_achievements
    items = "".join(
        f"<li style='opacity:{1 if a['id'] in got else 0.45}'>{a['icon'] if a['id'] in got else '❔'} "
        f"<b>{html.escape(a['name'])}</b>：{html.escape(a['desc'])}</li>" for a in ACHIEVEMENTS)
    return (f"<div style='font-family:sans-serif;font-size:13px'><b>成就 {len(got)}/{len(ACHIEVEMENTS)}</b>"
            f"<ul>{items}</ul></div>")


# ===================== v10：全畫面遊戲視窗的 HUD（疊在 3D 畫面上） =====================
# 3D 畫面佔滿整個視窗，其他東西用半透明的小元件疊在上面：
#   左上：⬅ 返回、關卡名稱（dialog 以外的文字都很小）｜右上：狀態小標籤（受損、步數、灰塵）＋ ⚙️ 選單
#   下方正中：笨笨最後一句話（深色半透明圓角框、白色大字）｜最下面：淡淡的輸入列
#   過關／失敗：正中間的結算卡片｜📜 紀錄：右側可以收起來的面板


THINK_TEXT = ((0, "🤔 想一下"), (3, "🤔 還在想"), (8, "🤔 想好久喔（急的話先按「停」）"))


def dialog_html(session, say="", thinking=False, waited=0.0):
    """笨笨的對話框：只顯示最後一句話。模型在想的時候顯示「想一下…」（等越久字越不一樣，看得出來沒當掉）。"""
    if thinking:
        label = [txt for sec, txt in THINK_TEXT if waited >= sec][-1]
        body = f"<span class='bd-thinking'>{label}<i>.</i><i>.</i><i>.</i></span>"
    else:
        body = html.escape(say or "……")
    emo = EMOTION_ICON.get(session.emotion, "🤖") if session.mode == "silly" else "🤖"
    return f"<div class='bd-dlg'><div class='bd-dlg-name'>{emo} 笨笨</div><div class='bd-dlg-text'>{body}</div></div>"


def damage_chip(game):
    """受損程度的小標籤：完好／冒煙……／爆炸。"""
    from ..world.constants import DAMAGE_STAGES, MAX_DAMAGE
    if game.damage <= 0:
        return "<span class='bd-chip' title='受損程度'>🛠️ 完好</span>"
    if game.damage >= MAX_DAMAGE:
        return "<span class='bd-chip bd-chip-bad' title='受損程度'>💥 爆炸了</span>"
    icon, _ = DAMAGE_STAGES[game.damage]
    left = MAX_DAMAGE - game.damage
    bad = " bd-chip-bad" if left <= 2 and game.can_explode else ""
    tip = "新手關不會爆炸" if not game.can_explode else f"再出事 {left} 次就爆炸；回充電座可以修一級"
    return (f"<span class='bd-chip{bad}' title='{html.escape(tip, quote=True)}'>{icon} 受損 "
            f"{game.damage}/{MAX_DAMAGE - 1}</span>")


def status_chips_html(session):
    """右上角的狀態小標籤：受損、剩下步數、剩下灰塵（有指令上限的自訂關卡再加剩幾句）。"""
    g = session.game
    chips = [damage_chip(g)]
    if g.step_limit:
        left = g.steps_left
        warn = " bd-chip-bad" if left <= 20 else ""
        chips.append(f"<span class='bd-chip{warn}' title='走超過步數上限就失敗（1 步＝50 公分）'>👣 剩 {left} 步</span>")
    else:
        chips.append(f"<span class='bd-chip' title='已經走了幾步（1 步＝50 公分）'>👣 {g.steps} 步</span>")
    chips.append(f"<span class='bd-chip' title='還沒吸的灰塵'>🧹 剩 {len(g.dirt)} 坨</span>")
    if session.commands_left() is not None:
        left = session.commands_left()
        warn = " bd-chip-bad" if left <= 3 else ""
        chips.append(f"<span class='bd-chip{warn}' title='這一關的指令上限'>💬 剩 {left} 句</span>")
    return "<div class='bd-chips'>" + "".join(chips) + "</div>"


def log_html(session, events=()):
    """📜 紀錄面板（預設收起來）：本關說明、最近的事件、指令紀錄。"""
    return ("<div class='bd-log'>"
            f"{tip_html(session)}{modifiers_html(session)}"
            f"<div class='bd-log-h'>最近發生的事</div>{events_html(events) or '<div class=bd-muted>還沒有事件</div>'}"
            f"{history_html(session, limit=12)}</div>")


def result_card_html(session, has_next=False):
    """過關／失敗時正中間的結算卡片，附上「再玩一次」「下一關」「回主畫面」。"""
    r = session.result
    if not r or not session.gameplay:
        return ""
    ok = r["cleared"]
    title = "🎉 過關！" if ok else "💀 失敗"
    reason = "" if ok else f"<div class='bd-res-reason'>{html.escape(FAIL_TEXT.get(r.get('failed'), '這一關沒過'))}</div>"
    rows = "".join(f"<tr><td>{html.escape(k)}</td><td>{v:+d}</td></tr>" for k, v in r["breakdown"].items())
    par = f"（標準 {r['par']} 句）" if r.get("par") else ""
    why = star_checks_html(r)
    ach = "".join(f"<div class='bd-res-ach'>🏅 <b>{html.escape(a['icon'] + ' ' + a['name'])}</b>：{html.escape(a['desc'])}</div>"
                  for a in session.new_achievements)
    quote = f"<div class='bd-res-quote'>本關金句：「{html.escape(r['quote'])}」</div>" if r.get("quote") else ""
    btns = "<button class='bd-cardbtn' data-act='reset'>↺ 再玩一次</button>"
    if ok and has_next:
        btns += "<button class='bd-cardbtn bd-cardbtn-go' data-act='next'>▶ 下一關</button>"
    btns += "<button class='bd-cardbtn' data-act='back'>⬅ 回主畫面</button>"
    return (f"<div class='bd-result {'bd-result-ok' if ok else 'bd-result-fail'}'>"
            f"<div class='bd-res-title'>{title} <span class='bd-res-stars'>{stars_text(r['stars'])}</span></div>{reason}"
            f"{why}<div class='bd-res-line'>總分 <b>{r['score']}</b>｜指令 {r['n_commands']} 句{par}</div>"
            f"<table class='bd-res-table'>{rows}</table>{quote}{ach}<div class='bd-res-btns'>{btns}</div></div>")


FAIL_TEXT = {"exploded": "💥 笨笨爆炸了", "time_up": "👣 步數用完了", "out_of_battery": "🪫 笨笨沒電了"}
