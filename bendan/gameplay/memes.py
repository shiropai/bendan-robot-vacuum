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

---

## 3D 演出（cat memes ＋ 場景彩蛋）

除了頭上的迷因圖，3D 畫面還有一組「演出」：觸發時貓（或整個場景）演約 1～5 秒，音效全部用 WebAudio
即時合成（振盪器＋雜訊），沒有下載任何音檔。判斷在這裡（純函式＋一個小追蹤器），畫面在 `bendan/ui/scene3d.js`。

貓的演出一次只選一個（`pick_cat_meme`，第一個成立的勝出）：

| 優先 | id | 演出 | 觸發 |
|---|---|---|---|
| 1 | oiia | OIIA 轉圈貓：原地加速轉圈＋「oo-ii-aa」 | `over == "exploded"` 或事件 `exploded` |
| 2 | xp_shutdown | XP 關機聲：四音下行和弦，畫面 2.5 秒變暗（換關／重來才恢復） | `over == "out_of_battery"` 或事件 `out_of_battery` |
| 3 | sad_violin | 悲傷小提琴：貓坐下看笨笨＋慢板下行旋律 | 其他失敗（time_up、owner_faint…） |
| 4 | maxwell | Maxwell 跳舞貓：上下彈＋左右扭＋輕快旋律 | 過關（game.cleared） |
| 5 | banana_cat | 香蕉貓哭：低頭＋掉眼淚＋「哇～」 | 連續 `BANANA_STREAK`（3）句都被罵（語氣標籤「罵人」） |
| 6 | scream_cat | 尖叫貓：嚇得跳起來＋尖叫 | 小強出現（場上蟑螂數變多，追蹤器判斷） |
| 7 | huh | Huh 貓：歪頭＋「蛤？」 | 被罵（「罵人」或 emotion「害怕」）或事件 `collision` |
| 8 | clap | 黑貓拍手：站起來拍手 4～6 下 | 事件 `docked`、`charged` |

可以跟貓同時發生的場景演出（`scene_extras` ＋ `CatMemeTracker`）：

| id | 演出 | 觸發 |
|---|---|---|
| backrooms | 後室：燈變病態黃、日光燈閃 4 秒＋60/120 Hz 嗡嗡聲，之後恢復原本燈光 | 最近 `BACKROOMS_TURNS`（6）句指令結束時笨笨都在 `BACKROOMS_SPAN`（2）格見方內 |
| tralalero | Tralalero Tralala：三腳穿球鞋的藍鯊魚跑過地板 | 最近 `TRALALERO_TURNS`（4）句內撞到 `TRALALERO_HITS`（3）次 |
| bombardiro | Bombardiro Crocodilo：鱷魚頭轟炸機從天花板下飛過 | 跟 oiia 一起（爆炸） |
| cappuccina | Ballerina Cappuccina：咖啡杯頭芭蕾舞者單腳轉圈 | 跟 maxwell 一起（過關） |
| tung_sahur | Tung Tung Tung Sahur：木頭人拿球棒從房間另一頭走過來 | **只在前端判斷**：🌙 夜間（或暗的關卡）且笨笨 20 秒沒動；下一句指令就退場 |

義大利 brainrot 角色優先用 `bendan/assets/3d/brainrot/<id>.glb`（有才送），沒有就用程式拼的簡單幾何當備案。

### 跟著關卡解鎖、越後面越常出現

關卡順序＝`bendan/world/levels.py` 的 LEVELS（key 0 是第 1 關新手訓練場 … key 10 是第 11 關除夕大掃除）。
解鎖是累加的；"eval"（評估場景）完全沒有演出；"daily"、"random:…" 這種挑戰關當作第 11 關（全開）。

| 第幾關 | 關卡 | 新解鎖 |
|---|---|---|
| 1 | 新手訓練場 | （全部沒有） |
| 2 | 客廳初體驗 | clap、huh |
| 3 | 不准進臥室 | maxwell |
| 4 | 貓咪與樂高地獄 | oiia、scream_cat |
| 5 | 狗狗的驚喜 | sad_violin |
| 6 | 派對後的早晨 | banana_cat、cappuccina |
| 7 | 婆婆十分鐘後到 | tralalero |
| 8 | 叛逆期 | xp_shutdown |
| 9 | 記憶體不足 | backrooms |
| 10 | 颱風夜停電 | tung_sahur |
| 11 | 除夕大掃除 | bombardiro（全部） |

解鎖的演出觸發時，以機率 `act_chance(level)` 真的演：第 2 關 0.35，線性升到第 11 關 1.0。
骰子是可重現的（`act_rolls`：關卡 key＋演出 id＋第幾句指令的 CRC32），不用全域亂數。
tung_sahur 由前端判斷，所以 tracker 另外回傳 `allow`（已解鎖清單）和 `tung`（這一句有沒有骰中）。
除錯用的 `root.__bendan3d.playAct(id)` 不受關卡限制。

`CatMemeTracker.update(...)` 每次重畫呼叫一次，回傳 `{"acts": [[id, seq], ...], "turn": n, "allow": [...], "tung": bool}`；
seq 是全域遞增的序號，前端只演 seq 比上次看到的大的演出（同一個狀態持續好幾幀不會重播）。
"""
import zlib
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


# ---------- 3D 演出（說明見模組開頭的第二張表）----------
CAT_MEMES = {
    "oiia": "OIIA 轉圈貓",
    "xp_shutdown": "Windows XP 關機聲",
    "sad_violin": "悲傷小提琴",
    "maxwell": "Maxwell 跳舞貓",
    "banana_cat": "香蕉貓哭",
    "scream_cat": "尖叫貓",
    "huh": "Huh 貓",
    "clap": "黑貓拍手",
}
CAT_ORDER = tuple(CAT_MEMES)
SCENE_ACTS = {
    "backrooms": "後室（燈光閃爍）",
    "tralalero": "Tralalero Tralala",
    "bombardiro": "Bombardiro Crocodilo",
    "cappuccina": "Ballerina Cappuccina",
    "tung_sahur": "Tung Tung Tung Sahur（只在前端觸發）",
}
CLAP_EVENTS = frozenset({"docked", "charged"})
QUIET_FAILS = frozenset({"exploded", "out_of_battery"})      # 有自己的演出，不算「悲傷小提琴」
BANANA_STREAK = 3
BACKROOMS_TURNS, BACKROOMS_SPAN = 6, 2
TRALALERO_TURNS, TRALALERO_HITS = 4, 3
TUNG_IDLE_S = 20                                              # 前端用（scene3d.js 的 TUNG_IDLE_MS）
ACT_KEEP = 12                                                 # scene_state 最多帶幾筆最近的演出


def pick_cat_meme(*, over="", events=(), tags=(), emotion=None, cleared=False, scold_streak=0, roach_appeared=False):
    """貓要演哪一個（CAT_ORDER 之一）或 None。

    - over：game.failed（"exploded"、"out_of_battery"、"time_up"…）或 ""
    - events：這一回合的事件（dict 或 type 字串）
    - tags／emotion：同 pick_meme（「罵人」、「害怕」）
    - cleared：game.cleared
    - scold_streak：連續幾句被罵（含這一句）
    - roach_appeared：這一幀小強變多了
    """
    types, ev_tags = _event_types_and_tags(events)
    all_tags = set(tags or ()) | ev_tags
    scolded = SCOLD_TAG in all_tags or emotion == "害怕"
    matched = {
        "oiia": over == "exploded" or "exploded" in types,
        "xp_shutdown": over == "out_of_battery" or "out_of_battery" in types,
        "sad_violin": bool(over) and over not in QUIET_FAILS and over != "clear",
        "maxwell": bool(cleared),
        "banana_cat": SCOLD_TAG in all_tags and scold_streak >= BANANA_STREAK,
        "scream_cat": bool(roach_appeared),
        "huh": scolded or "collision" in types,
        "clap": bool(types & CLAP_EVENTS),
    }
    return next((m for m in CAT_ORDER if matched[m]), None)


def scene_extras(cat_meme):
    """跟貓的演出一起出現的場景演出：爆炸 → 轟炸機鱷魚，過關 → 咖啡杯芭蕾。"""
    return {"oiia": ["bombardiro"], "maxwell": ["cappuccina"]}.get(cat_meme, [])


def backrooms_due(positions, turns=BACKROOMS_TURNS, span=BACKROOMS_SPAN):
    """最近 turns 句的位置（[(x, y), ...]，舊→新）都在 span 格見方內 → True。"""
    pts = list(positions)[-turns:]
    if len(pts) < turns:
        return False
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return max(xs) - min(xs) <= span and max(ys) - min(ys) <= span


# 關卡解鎖（累加）：第幾關 → 這一關新解鎖的演出。關卡 key 0～10＝第 1～11 關
MEME_UNLOCKS = (
    (1, ()),
    (2, ("clap", "huh")),
    (3, ("maxwell",)),
    (4, ("oiia", "scream_cat")),
    (5, ("sad_violin",)),
    (6, ("banana_cat", "cappuccina")),
    (7, ("tralalero",)),
    (8, ("xp_shutdown",)),
    (9, ("backrooms",)),
    (10, ("tung_sahur",)),
    (11, ("bombardiro",)),
)
MAX_TIER = MEME_UNLOCKS[-1][0]
CHANCE_FIRST, CHANCE_LAST = 0.35, 1.0               # 第 2 關 → 第 11 關，線性


def meme_tier(level_id):
    """關卡 key → 第幾關（1～11）。"eval" → 0（沒有演出）；None、daily、random:… → 11（全開）。"""
    if level_id == "eval":
        return 0
    if isinstance(level_id, int):
        return max(1, min(MAX_TIER, level_id + 1))
    return MAX_TIER


def unlocked_acts(level_id):
    """這一關可以演哪些（frozenset）。"""
    tier = meme_tier(level_id)
    return frozenset(a for t, acts in MEME_UNLOCKS if t <= tier for a in acts)


def act_chance(level_id):
    """解鎖的演出觸發時真的演的機率：第 1 關（和 eval）0，第 2 關 0.35，線性升到第 11 關 1.0。"""
    tier = meme_tier(level_id)
    if tier < 2:
        return 0.0
    return CHANCE_FIRST + (CHANCE_LAST - CHANCE_FIRST) * (tier - 2) / (MAX_TIER - 2)


def act_rolls(level_id, act, turn):
    """可重現的骰子：同一關、同一個演出、同一句指令永遠是同一個結果。"""
    if act not in unlocked_acts(level_id):
        return False
    p = act_chance(level_id)
    return p >= 1.0 or zlib.crc32(f"{level_id}|{act}|{turn}".encode()) / 2 ** 32 < p


class CatMemeTracker:
    """記住跨回合的東西（連續被罵、位置、撞牆次數、小強數），決定這一幀有沒有「新的」演出。

    每個演出拿一個全域遞增的 seq；同一回合同一個演出只會觸發一次（狀態持續好幾幀也一樣）。
    seq 換關也不歸零，前端只要看「比上次大」就好。
    """

    def __init__(self):
        self.seq = 0
        self.acts = []                    # [[id, seq], ...] 最近 ACT_KEEP 筆
        self.uid = object()

    def _new_game(self, uid, roaches):
        self.uid, self.roaches = uid, roaches
        self.scolds, self.pos, self.hits, self.hits_used = {}, {}, {}, {}
        self.played, self.played_turn = set(), None
        self.bk_last = -1

    def _fire(self, act, turn):
        if (act, turn) in self.played:
            return
        self.played.add((act, turn))
        if self.level is not None and not act_rolls(self.level, act, turn):   # 還沒解鎖，或這次沒骰中
            return
        self.seq += 1
        self.acts = (self.acts + [[act, self.seq]])[-ACT_KEEP:]

    def update(self, *, uid, turn, pos, tags=(), emotion=None, events=(), over="", cleared=False, roaches=0,
               thinking=False, level=None):
        """level：關卡 key（決定解鎖和機率）；None＝不限制（測試、工具用）。"""
        self.level = level
        if uid != self.uid:
            self._new_game(uid, roaches)
        if turn != self.played_turn:
            self.played = {k for k in self.played if k[1] == turn}
            self.played_turn = turn
        types, ev_tags = _event_types_and_tags(events)
        self.scolds[turn] = self.scolds.get(turn, False) or SCOLD_TAG in (set(tags or ()) | ev_tags)
        streak, t = 0, turn
        while self.scolds.get(t):
            streak, t = streak + 1, t - 1
        hits = sum(1 for e in events or () if (e if isinstance(e, str) else e.get("type")) == "collision")
        self.hits[turn] = max(self.hits.get(turn, 0), hits)
        roach_appeared, self.roaches = roaches > self.roaches, roaches
        game_over = bool(over) or bool(cleared)
        # 後室：新的一句開始時，看前面 BACKROOMS_TURNS 句「結束時」的位置
        if not game_over and turn not in self.pos:
            done = [self.pos[k] for k in range(turn - BACKROOMS_TURNS, turn) if k in self.pos and k > self.bk_last]
            if backrooms_due(done):
                self._fire("backrooms", turn)
                self.bk_last = turn - 1
        self.pos[turn] = tuple(pos)
        # Tralalero：最近 TRALALERO_TURNS 句撞到幾次（已經演過的不再算）
        window = range(turn - TRALALERO_TURNS + 1, turn + 1)
        if sum(self.hits.get(k, 0) - self.hits_used.get(k, 0) for k in window) >= TRALALERO_HITS:
            self._fire("tralalero", turn)
            self.hits_used = dict(self.hits)
        # 等模型回覆時 emotion 還是上一句的，不算（不然新的一句一開始就重播上一句的「蛤？」）
        cat = pick_cat_meme(over=over, events=events, tags=tags, emotion=None if thinking else emotion,
                            cleared=cleared, scold_streak=streak, roach_appeared=roach_appeared)
        if cat:
            for act in [cat] + scene_extras(cat):
                self._fire(act, turn)
        allow = sorted(unlocked_acts(level)) if level is not None else sorted(CAT_MEMES) + sorted(SCENE_ACTS)
        tung = "tung_sahur" in allow and (level is None or act_rolls(level, "tung_sahur", turn))
        return {"acts": [list(a) for a in self.acts], "turn": turn, "allow": allow, "tung": tung}
