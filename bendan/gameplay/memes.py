"""迷因反應圖：決定笨笨頭上要飄哪一張迷因圖（純函式、可重現，不碰畫面）。

圖檔放在 `bendan/assets/memes/<id>.jpg`（256×256）。

依優先順序檢查狀態，第一個成立的狀態勝出；同一狀態有多張圖時用
`pool[turn % len(pool)]` 選圖 → 同一回合永遠是同一張，下一回合輪到下一張。

| 優先 | 狀態 | 訊號（來自 session / game） |
|---|---|---|
| 1 | exploded | `over == "exploded"`（game.failed）或事件 `exploded` |
| 2 | damaged | `damaged=True`（game.damage > 0）或事件 `damaged` |
| 3 | thinking | `thinking=True`（背景執行緒在等模型） |
| 4 | scolded | 語氣標籤「罵人」（mood.turn_tags 或 `tone` 事件的 tags），或 emotion「害怕」 |
| 5 | blaming | 事件 `collision`（撞到東西）、`refused`（拒絕指令）、`dazed`（當機發呆＝沒照指令做） |
| 6 | docked | 事件 `docked`、`charged`、`dock_repair` |
| 7 | smug | emotion「得意」 |
| 8 | wronged | emotion「委屈」 |
| 9 | angry | emotion「生氣」 |
| 10 | happy | emotion「開心」（沿用回充的圖池） |
| – | 其他（「普通」或沒什麼事） | None：不顯示圖 |

呼叫範例（之後由 session / widget 接進 scene_state，這裡不接線）::

    from bendan.gameplay.memes import pick_meme
    meme = pick_meme(
        emotion=session.emotion,                 # LLM 回的情緒：開心/普通/委屈/生氣/得意/害怕
        tags=session.mood.turn_tags,             # 這一句的語氣標籤，例如 ["罵人", "催促"]
        thinking=thinking,                       # 正在等模型回覆
        damaged=game.damage > 0,                 # 受損冒煙中（還沒爆）
        over=game.failed or "",                  # "exploded" / "time_up" / ...
        events=session.current["events"] if session.current else (),   # 這一回合的事件（dict 或 type 字串）
        turn=session.n_commands,                 # 第幾句指令（任何遞增整數都行）
    )
    # meme 是 None 或 id，例如 "dafoe" → 圖檔 bendan/assets/memes/dafoe.jpg
"""
from pathlib import Path

SOURCE = "迷因圖片來源：Know Your Meme（knowyourmeme.com），僅供課程專題（期末作品）非商業使用。"

MEME_DIR = Path(__file__).resolve().parent.parent / "assets" / "memes"

MEMES = {
    "odysseus": "奧德修斯回頭（爆炸了）",
    "this_is_fine": "這很好（著火了還在笑）",
    "harold": "隱藏痛苦的哈洛德",
    "thinking_monkey": "思考中的猴子",
    "math_lady": "數學女士（一臉困惑）",
    "huh_cat": "蛤？貓",
    "dafoe": "抬頭驚恐",
    "pikachu": "皮卡丘驚訝臉",
    "yellow_emoji": "黃臉驚嚇",
    "monkey_puppet": "猴子布偶偷瞄（心虛）",
    "chloe": "克蘿伊側眼（無辜）",
    "doakes": "道克斯：我盯著你",
    "son": "那是我兒子（驕傲）",
    "doge": "柴犬 Doge（開心）",
    "roll_safe": "指腦袋（我好聰明）",
    "troll": "賤笑臉",
    "disaster_girl": "災難女孩（壞笑）",
    "hamster": "委屈倉鼠",
    "crying_cat": "哭哭貓",
    "cheems": "Cheems（可憐）",
    "smudge": "餐桌貓 Smudge（不爽）",
    "mocking_spongebob": "嘲諷海綿寶寶",
}

POOLS = {
    "exploded": ("odysseus",),
    "damaged": ("this_is_fine", "harold"),
    "thinking": ("thinking_monkey", "math_lady", "huh_cat"),
    "scolded": ("dafoe", "pikachu", "yellow_emoji"),             # 被罵 → 驚恐
    "blaming": ("monkey_puppet", "chloe", "doakes"),             # 甩鍋 → 無辜、心虛
    "docked": ("son", "doge"),                                   # 回充 → 開心
    "smug": ("roll_safe", "troll", "disaster_girl"),
    "wronged": ("hamster", "crying_cat", "cheems"),
    "angry": ("smudge", "mocking_spongebob"),
}
POOLS["happy"] = POOLS["docked"]                                 # 開心沿用回充的圖池

STATE_ORDER = ("exploded", "damaged", "thinking", "scolded", "blaming", "docked", "smug", "wronged", "angry",
               "happy")

# 事件 type（bendan/world/game.py、bendan/session.py 裡 E(...) 的第一個參數）
EXPLODE_EVENTS = frozenset({"exploded"})
DAMAGE_EVENTS = frozenset({"damaged"})
# 甩鍋／心虛：撞到東西（collision）、拒絕指令（refused）、當機發呆不照做（dazed）。
# dazed 也算「沒照指令做」，比放在 thinking 更合理（thinking 是真的在等模型）。
BLAME_EVENTS = frozenset({"collision", "refused", "dazed"})
DOCK_EVENTS = frozenset({"docked", "charged", "dock_repair"})
SCOLD_TAG = "罵人"
EMOTION_STATE = {"害怕": "scolded", "得意": "smug", "委屈": "wronged", "生氣": "angry", "開心": "happy"}


def _event_types_and_tags(events):
    """把事件（dict 或 type 字串）整理成 (type 集合, 語氣標籤集合)。"""
    types, tags = set(), set()
    for e in events or ():
        if isinstance(e, str):
            types.add(e)
        elif isinstance(e, dict):
            t = e.get("type")
            if t:
                types.add(t)
            if t == "tone":
                tags.update(e.get("tags") or ())
    return types, tags


def meme_state(*, emotion=None, tags=(), thinking=False, damaged=False, over="", events=(), turn=0):
    """回傳狀態名稱（STATE_ORDER 之一）或 None。參數同 pick_meme；turn 在這裡用不到。"""
    types, ev_tags = _event_types_and_tags(events)
    all_tags = set(tags or ()) | ev_tags
    matched = {
        "exploded": over == "exploded" or bool(types & EXPLODE_EVENTS),
        "damaged": bool(damaged) or bool(types & DAMAGE_EVENTS),
        "thinking": bool(thinking),
        "scolded": SCOLD_TAG in all_tags or emotion == "害怕",
        "blaming": bool(types & BLAME_EVENTS),
        "docked": bool(types & DOCK_EVENTS),
    }
    emo_state = EMOTION_STATE.get(emotion)
    if emo_state and emo_state != "scolded":
        matched[emo_state] = True
    return next((s for s in STATE_ORDER if matched.get(s)), None)


def pick_meme(*, emotion=None, tags=(), thinking=False, damaged=False, over="", events=(), turn=0):
    """決定要飄哪張迷因圖，回傳 id（MEMES 的 key）或 None（不顯示）。

    - emotion：session.emotion（開心/普通/委屈/生氣/得意/害怕）
    - tags：這一句的語氣標籤（mood.turn_tags），例如 ("罵人",)
    - thinking：正在等模型回覆
    - damaged：機器人受損但還沒爆（game.damage > 0）
    - over：game.failed（"exploded" 等）或 ""
    - events：這一回合的事件，dict（有 "type"）或 type 字串都可以
    - turn：遞增整數（例如第幾句指令），同一回合同一張、下一回合輪下一張
    """
    state = meme_state(emotion=emotion, tags=tags, thinking=thinking, damaged=damaged, over=over, events=events)
    if state is None:
        return None
    pool = POOLS[state]
    return pool[int(turn) % len(pool)]


def meme_path(meme_id):
    """迷因 id → 圖檔路徑。"""
    return MEME_DIR / f"{meme_id}.jpg"
