"""文字模式與即時模式共用的「斜線指令」。"""
from ..render.hud import achievements_html, levels_html
from ..world.levels import CAMPAIGN, get_level, level_title

HELP = """<div style='font-family:sans-serif;font-size:13px'>
<b>斜線指令</b>：<code>/levels</code> 選關畫面｜<code>/level 3</code>、<code>/level daily</code> 換關｜<code>/next</code> 下一關｜
<code>/reset</code> 重來｜<code>/mode serious</code>、<code>/mode silly</code> 換模式｜<code>/achievements</code> 成就｜
<code>/guard</code> 開關禁區護欄｜<code>/unlock</code> 解鎖全部關卡｜<code>q</code> 離開<br>
<b>玩法提示</b>：說「請」「謝謝」、稱讚它 → 笨笨會撒嬌；罵它、催它、一直重複 → 它會頂嘴（只是嘴巴上，還是會做）。
失敗只有兩種：笨笨爆炸、步數用完。「停」「回充」永遠有效。<br>
<b>星星</b>：全部吸完 ⭐、沒有受損 ⭐、步數用不到一半 ⭐。<br>
<b>小心受損</b>：撞到牆、家具、寵物，或吸到襪子、水、樂高、電線、便便 → 一次壞一級：冒煙 💨 → 噴火花 ⚡ → 濃煙＋燈號亂閃 🌫️ → 起火 🔥 → 過熱警報 🚨，
第 6 次整台爆炸 💥（這關失敗）。掉進地洞 🕳️ 也會摔壞；回充電座 🔋 或撿到維修包 🧰 可以修一級。新手關（0–2）不會爆炸。<br>
<b>看方向</b>：3D 畫面預設相機跟在笨笨背後（畫面的左右＝笨笨的左右），笨笨身上的黃色箭頭和 LED 眼睛朝向正前方；
畫面右上角的視角按鈕按一下換下一個（🎥 跟隨 → 👀 笨笨視角 → 🗺️ 俯瞰 → 📹 監視器）；點畫面不會亂換視角。<br>
<b>🎬 錄影</b>：遊戲視窗右上角「🎬 錄影」把 3D 畫面連同字幕（主人的指令、笨笨的回話）和音效錄成影片檔，錄影時每 5 秒自動換機位（跟隨 → 監視器 → 笨笨視角 → 俯瞰；監視器每次換一個角落），再按一次「⏹ 停止錄影」就會下載。笨笨的語音錄不進去，所以有字幕。</div>"""

VIEW_TEXT = ("🧊 v8 起遊戲畫面只有 3D：畫面右上角的視角按鈕按一下換下一個（🎥 跟隨 → 👀 笨笨視角 → 🗺️ 俯瞰 → 📹 監視器）；點畫面不會亂換視角。"
             "（文字模式用俯視地圖）")


COAX_LINES = ["笨笨你好棒，拜託你了～", "對不起剛剛太兇了，你最乖了！", "謝謝笨笨，辛苦了！"]   # v10 起畫面沒有「哄一下」按鈕


def parse_level_arg(arg):
    arg = arg.strip()
    if arg.isdigit():
        return int(arg)
    if arg == "daily" or arg.startswith("random:"):
        return arg
    raise ValueError(arg)


def change_level(session, level_id):
    """回傳 (成功?, 說明文字)。"""
    try:
        get_level(level_id)
    except (KeyError, RuntimeError):
        return False, f"沒有這一關：{level_id}"
    if not session.progress.is_unlocked(level_id):
        return False, f"🔒 {level_title(level_id)} 還沒解鎖：先通關前一關（或輸入 /unlock）。"
    session.reset(level_id)
    return True, session.game.cfg["intro"]


def next_level(session):
    lid = session.game.level_id
    if lid in CAMPAIGN and CAMPAIGN.index(lid) + 1 < len(CAMPAIGN):
        return change_level(session, CAMPAIGN[CAMPAIGN.index(lid) + 1])
    return change_level(session, "daily")


def handle_slash(session, text):
    """處理斜線指令。回傳 None（不是斜線指令）或 dict(say=..., html=...)。"""
    if not text.startswith("/"):
        return None
    cmd, _, arg = text[1:].partition(" ")
    cmd = cmd.lower()
    if cmd == "help":
        return {"say": "指令說明在下面 👇", "html": HELP}
    if cmd == "levels":
        return {"say": "選一關吧！（/level N）", "html": levels_html(session.progress)}
    if cmd in ("achievements", "ach"):
        return {"say": "看看你解鎖了哪些成就。", "html": achievements_html(session.progress)}
    if cmd == "level":
        try:
            ok, msg = change_level(session, parse_level_arg(arg))
        except ValueError:
            ok, msg = False, f"用法：/level 0～{CAMPAIGN[-1]}、/level daily、/level random:任意文字"
        return {"say": msg, "html": "", "changed": ok}
    if cmd == "next":
        ok, msg = next_level(session)
        return {"say": msg, "html": "", "changed": ok}
    if cmd == "reset":
        session.reset()
        return {"say": session.game.cfg["intro"], "html": "", "changed": True}
    if cmd == "mode":
        session.agent.mode = "serious" if "serious" in arg else "silly"
        return {"say": f"切換成{'正經' if session.mode == 'serious' else '賣蠢'}模式。", "html": ""}
    if cmd in ("guard", "guardrail"):
        if not session.guard_allowed:
            return {"say": "🛡️ 這一關的護欄壞掉了（進階關卡不能開），自己小心禁區！", "html": ""}
        session.guardrail = (arg.strip() != "off") if arg.strip() else not session.guardrail
        state = "開啟：闖禁區的計畫會被程式攔下" if session.guardrail else "關閉：笨笨可能會闖禁區（扣 100 分）"
        return {"say": f"🛡️ 護欄{state}。", "html": ""}
    if cmd == "view":
        return {"say": VIEW_TEXT, "html": ""}
    if cmd == "unlock":
        session.progress.unlock_all = True
        return {"say": "🔓 全部關卡解鎖！", "html": levels_html(session.progress)}
    return {"say": f"看不懂的指令：/{cmd}（輸入 /help 看說明）", "html": ""}
