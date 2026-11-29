"""3D 視角用的世界狀態（JSON）：Python 負責「算」，瀏覽器的 Three.js 負責「畫」。

遊戲視窗重畫時，把 JSON 放進畫面裡隱藏的 `<script type="application/json">`；前端 JS 看到內容變了就更新 3D 場景
（笨笨的移動、轉向用補間動畫，看起來是滑過去的）。

v10 分成兩份，只送變動的部分：
- 靜態（`.bd-static`）：地圖大小、牆、地板、家具、房間。一關只送一次（停電關看到新的格子、禁區變了才再送）。
- 動態（`.bd-state`）：灰塵、物件、笨笨、特效……每次重畫都送，但很小。
兩份都帶 `skey`：前端只在兩份的 skey 對得上時才合起來用（靜態那份比較晚到就等一下）。
"""
import json

from .board import EMOJI, EMOTION_ICON, FORBIDDEN_FILL, ROOM_COLORS, lid_color


def static_key(game):
    """靜態那份的版本：換關／重來（uid）、停電關看過的格子數、禁區。這些沒變就不用重送。"""
    return f"{game.uid}|{len(game.seen)}|{','.join(sorted(game.forbidden))}"


def scene_static(game):
    """不太會變的部分：地圖、牆、地板（含迷霧）、家具、房間。"""
    tiles = []
    for y in range(game.h):
        for x in range(game.w):
            p = (x, y)
            if p in game.walls and p not in game.furniture:     # 家具底下要鋪地板
                continue
            room = game.room_of(p)
            color = FORBIDDEN_FILL if room in game.forbidden else ROOM_COLORS.get(room, ROOM_COLORS["客廳"])
            tiles.append([x, y, color, 1 if game.visible(p) else 0, room])
    vis = game.visible
    return {
        "skey": static_key(game), "w": game.w, "h": game.h, "level": str(game.level_id), "gid": game.uid,
        "walls": [[x, y, 1 if (vis((x, y)) or any(vis((x + a, y + b)) for a, b in ((0, 1), (1, 0), (0, -1), (-1, 0))))
                   else 0] for x, y in sorted(game.walls) if (x, y) not in game.furniture],
        # v8：家具（兩格寬的只送第一格）：[x, y, 代號, 背後的牆在哪個方向, 佔幾格, 第二格方向 sx, sy]
        "furniture": [[f["x"], f["y"], f["key"], f["back"], f["span"], f["sx"], f["sy"]]
                      for f in game.furniture.values() if f["part"] == 0],
        "tiles": tiles,
        "rooms": [[name, (x0 + x1 + 1) / 2, (y0 + y1 + 1) / 2, name in game.forbidden]
                  for name, (x0, y0, x1, y1) in game.rooms.items()],
    }


def scene_dynamic(game, mood=None, emotion=None, thinking=False, tick=0.25):
    """每次重畫都會變的部分（小）：灰塵、物件、笨笨、特效、結束了沒。"""
    vis = game.visible
    return {
        "skey": static_key(game),
        "fx": [list(f) for f in game.fx],
        "dirt": [[x, y] for x, y in sorted(game.dirt) if vis((x, y))],
        "objects": [[x, y, EMOJI[o]] for (x, y), o in sorted(game.objects.items()) if vis((x, y))],
        "home": list(game.home) if game.home else None,
        "robot": {"x": game.pos[0], "y": game.pos[1], "facing": game.facing,
                  "lid": lid_color(mood, emotion), "emotion": EMOTION_ICON.get(emotion, ""),
                  "thinking": bool(thinking), "low": game.has_battery and game.battery_pct < 25,
                  "driving": game.driving, "vac": game.vacuum,
                  "dmg": game.damage, "rider": "cat" if game.rider else None},
        "tick": tick,                    # 前端用來算等速移動的速度（每個 tick 走一格）
        "over": "clear" if game.cleared else (game.failed or ""),
        "dark": bool(game.dark),
    }


def scene_state(game, mood=None, emotion=None, thinking=False, tick=0.25):
    """完整的一份（靜態＋動態合起來）：座標都是格子 (x, y)，y 向下＝南。測試、除錯用。"""
    return {**scene_static(game), **scene_dynamic(game, mood, emotion, thinking, tick)}


def _script(cls, obj):
    data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f"<script type='application/json' class='{cls}'>{data}</script>"


def scene_static_html(game):
    return _script("bd-static", scene_static(game))


def scene_html(game, static=True, **kw):
    """3D 模式時放進 board widget 的內容：隱藏的 JSON（前端讀）＋操作提示。

    static=False：只放動態那份（遊戲視窗把靜態那份放在另一個 widget，沒變就不重送）。
    """
    return ((scene_static_html(game) if static else "") + _script("bd-state", scene_dynamic(game, **kw))
            + "<div class='bd-3dnote' style='font-size:12px;color:#888;text-align:center'>"
            "🧊 右上角的視角按鈕按一下換下一個：🎥 跟隨（畫面左右＝笨笨的左右）→ 👀 笨笨視角 → 🗺️ 俯瞰（可拖曳、滾輪縮放）→ 📹 監視器｜一步 50 公分</div>")
