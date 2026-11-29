"""語氣分析（靈感：《教妹妹開車》——語氣太兇，對方會頂嘴）。

v10：拿掉心情值。玩家「怎麼說」不影響分數、恍神率：
- 罵它「笨蛋」→ 一定先回嘴一句；一直催「快點」、連打驚嘆號 → 帶點委屈或酸你一句
- 說「請」「謝謝」、稱讚、道歉 → 語氣輕快、撒嬌
- （v10.1）罵它之後，它**不一定照做**，像真人一樣（`Temper`）：大多數時候嘴硬但照做，
  有時「假裝沒聽到」（繼續原本在做的事），有時「唱反調」（左右顛倒、掉頭、原地轉圈抗議）。
  一直罵會越來越容易鬧脾氣，好好說話會慢慢消氣，道歉或稱讚馬上氣消。
  照不照做是**程式**擲骰決定的（固定 seed 可重現），LLM 只負責把台詞演出來。畫面上不顯示任何數字。

語氣分析刻意用「規則式」而不是 LLM：結果穩定、可重現、沒有額外延遲。
`Mood` 類別只留給評估的「心情實驗」（`evaluation.run_mood_eval`），遊戲本身不再使用。
"""
from dataclasses import dataclass, field

POLITE = ["請", "麻煩", "拜託", "謝謝", "感謝", "辛苦了", "勞駕"]
PRAISE = ["好棒", "很棒", "真棒", "厲害", "好乖", "乖乖", "聰明", "可愛", "最棒", "讚", "做得好", "幹得好",
          "好厲害", "愛你", "棒棒"]
APOLOGY = ["對不起", "抱歉", "不好意思", "我錯了", "原諒"]
INSULT = ["笨蛋", "白痴", "白癡", "智障", "廢物", "垃圾", "蠢貨", "去死", "滾", "閉嘴", "破機器", "沒用", "爛機器",
          "腦殘", "低能", "北七"]
URGE = ["快點", "快一點", "趕快", "給我", "馬上", "到底", "搞什麼", "吼", "煩欸", "煩耶", "有完沒完"]

MAX_TONE_DELTA = 25   # 一句話對心情的影響上限

# (門檻, 名稱, 表情, 賣蠢強度修正, 拒絕機率)
TIERS = [
    (80, "開心", "😄", -1, 0.00),
    (50, "普通", "🙂", 0, 0.00),
    (25, "不爽", "😒", +1, 0.12),
    (0, "鬧彆扭", "😤", +2, 0.45),
]

EVENT_MOOD = {
    "lego": -6, "tangled": -4, "jammed": -4, "collision": -2, "sucked_dog": -5, "smeared": -8, "slip": -2,
    "suck_water": -6, "low_battery": -3, "doorbell": +2,
    "cleaned": +3, "charged": +6, "level_clear": +10, "sucked_cat": +1,   # 吸到貓……它其實有點得意
    "damaged": -8, "fell": -6, "banana": -3, "sucked_bad": -4, "quake": -3,              # v8
    "caught_roach": +5, "coin": +4, "cat_ride": +8, "repaired": +8, "toolbox": +3,
    "dock_repair": +6,                                                                    # v8.1
}

INSULT_REACTION = ("主人這句話在罵你：say 一定要先回嘴一句（委屈、傲嬌或酸回去都可以，不准罵髒話），"
                   "不要假裝沒聽到；actions 照你現在的心情決定")
# v10：遊戲裡沒有心情值了，語氣只影響台詞 → actions 一律照指令做（頂嘴只是嘴巴上）
TONE_LINES = [
    ("罵人", "主人這句話在罵你：say 一定要先回嘴一句（委屈、傲嬌或酸回去都可以，不准罵髒話），不要假裝沒聽到。"),
    ("催促", "主人在催你：say 帶點委屈或酸主人一句（例如「催什麼催，我輪子很短欸」）。"),
    ("大吼", "主人在對你大吼：say 可以抱怨主人很兇。"),
    ("一直重複", "主人一直重複同一句：say 可以吐槽「我聽到了啦」。"),
]
SWEET_LINE = "主人有好好說話（{tags}）：say 語氣輕快、可以撒嬌或得意一下。"
ACT_ANYWAY = "不管主人語氣怎樣，actions 都要照主人的指令做（頂嘴只是嘴巴上）。"

PROMPTS = {
    "開心": "主人對你很好，你很願意配合，actions 要照指令做好。say 語氣輕快、可以撒嬌。",
    "普通": "",
    "不爽": "主人剛剛語氣很差，你有點受傷。還是照做，但 say 要帶點委屈或酸主人一句。",
    "鬧彆扭": "你很受傷、正在鬧彆扭。say 要頂嘴，暗示主人要說「請」、稱讚你或道歉。",
}


def tone_prompt(tone, act_anyway=True):
    """【主人的語氣】那一段（v10）：只看主人「這一句」的語氣；沒有語氣標籤回傳空字串。

    act_anyway=False：這句笨笨決定鬧脾氣（`Temper`），不加「actions 照做」那句（改由【你的決定】說明）。"""
    if tone is None or not tone.tags:
        return ""
    lines = [text for tag, text in TONE_LINES if tag in tone.tags]
    if not lines and tone.coaxing:
        lines.append(SWEET_LINE.format(tags="、".join(tone.tags)))
    if not lines:
        return ""
    return "".join(lines) + (ACT_ANYWAY if act_anyway else "")


# ---------- v10.1 笨笨的脾氣：罵它之後照不照做（程式決定、LLM 演出）----------
TEMPER_WEIGHT = {"罵人": 2, "催促": 1, "大吼": 1, "一直重複": 1}   # 這句話讓它多氣幾分
GRUDGE_MAX = 6
TEMPER_CAP = 0.7            # 再怎麼罵，也還有三成會照做（不然這關玩不下去）
COMPLY, IGNORE, CONTRARY = "comply", "ignore", "contrary"

TEMPER_TEXT = {
    IGNORE: ("【你的決定】你被主人兇到不想理他，這次決定「假裝沒聽到」：actions 必須是 []（你原本在做的事會繼續做）。"
             "say 用一句話嘔氣（30 字以內），站在掃地機器人的立場，可以暗示主人好好說話或道歉你才理他。"
             "不要重複主人的指令內容。emotion 用「生氣」或「委屈」。"
             "say 範例：「哼，我沒聽到。」「兇屁喔，我繼續掃我的。」「你再罵一次試試看。」"),
    # 實測（課程伺服器）：叫模型「動作照寫、程式反過來」，三個模型八成以上自己就先反過來了 → 反兩次又變成照做。
    # 所以唱反調的動作由程式先算好（{how}），模型只要演台詞、actions 給 []。
    CONTRARY: ("【你的決定】你被主人兇得很不爽，這次決定「唱反調」：你會{how}（程式會幫你做，actions 必須是 []）。"
               "say 要嘴硬、說你偏要這樣做（30 字以內），要跟你真的會做的事對得上。emotion 用「生氣」或「得意」。"
               "say 範例：「叫我左轉？我偏要右轉！」「你兇我，我就往反方向走。」「我就是要轉圈圈，怎樣？」"),
}
TEMPER_EVENT = {
    IGNORE: "😤 笨笨在鬧脾氣，假裝沒聽到這句（原本在做的事繼續做）。好好說、道歉或誇它一下會比較聽話。",
    CONTRARY: "🙃 笨笨在唱反調：{how}。好好說、道歉或誇它一下會比較聽話。",
}
TEMPER_FLAG = {IGNORE: "😤 不理你", CONTRARY: "🙃 唱反調"}

_SWAP = {"turn_left": "turn_right", "turn_right": "turn_left", "vacuum_on": "vacuum_off", "vacuum_off": "vacuum_on"}


class Temper:
    """笨笨的脾氣（v10.1）。不顯示數字，只決定「這句照不照做」。

    grudge＝最近被兇了多少（0–6）：罵人 +2、催促／大吼／一直重複 +1；平常說話每句 -1；道歉、稱讚、說「請」直接歸零。
    這句有兇它：鬧脾氣機率 = 0.1 + 0.1 × grudge（最多 0.7）→ 罵一次約 3 成，連罵兩次約 5 成。
    這句沒兇它但還在氣頭上（grudge ≥ 3）：還是有一點機率不理你（氣還沒消）。新手關機率減半。
    鬧脾氣時一半「假裝沒聽到」、一半「唱反調」。
    """

    def __init__(self):
        self.grudge = 0
        self.counts = {IGNORE: 0, CONTRARY: 0}

    def chance(self, hit):
        if hit:
            return min(TEMPER_CAP, 0.1 + 0.1 * self.grudge)
        return max(0.0, 0.1 * (self.grudge - 2))

    def decide(self, tone, rng, gentle=False):
        """每句玩家指令呼叫一次（回饋回合、「停」「回充」不算）。回傳 COMPLY／IGNORE／CONTRARY。"""
        tags = set(tone.tags) if tone is not None else set()
        if tone is not None and (tone.coaxing or "道歉" in tags):
            self.grudge = 0
            return COMPLY
        hit = sum(TEMPER_WEIGHT.get(t, 0) for t in tags)
        self.grudge = min(GRUDGE_MAX, self.grudge + hit) if hit else max(0, self.grudge - 1)
        p = self.chance(hit) * (0.5 if gentle else 1.0)
        if p <= 0 or rng.random() >= p:
            return COMPLY
        choice = rng.choice([IGNORE, CONTRARY])
        self.counts[choice] += 1
        return choice


def contrary_actions(actions, rng):
    """唱反調：把主人要的動作（程式用規則解析的，不是模型給的）反過來做。回傳 (新的動作, 說明)。

    有轉彎或開關吸塵 → 左右顛倒、開關顛倒；只有往前走 → 先掉頭再走；什麼都沒有 → 原地轉一圈抗議。"""
    actions = list(actions)
    if any(a["op"] in _SWAP for a in actions):
        return [dict(a, op=_SWAP.get(a["op"], a["op"])) for a in actions], "把左右反過來做"
    if any(a["op"] in ("forward", "drive") for a in actions):
        return [{"op": "turn_left"}, {"op": "turn_left"}] + actions, "掉頭往反方向走"
    spin = "turn_left" if rng.random() < 0.5 else "turn_right"
    return [{"op": spin}] * 4, "原地轉一圈抗議"


@dataclass
class Tone:
    delta: int = 0
    tags: list = field(default_factory=list)
    coaxing: bool = False       # 有沒有好好說話（請／稱讚／道歉，且沒罵人）

    def describe(self):
        return "、".join(self.tags)


def _hits(text, words):
    return [w for w in words if w in text]


def analyze_tone(text, previous=None):
    """分析玩家這句話的語氣，回傳 Tone。"""
    t = text.strip()
    tone = Tone()
    if polite := _hits(t, POLITE):
        tone.delta += min(4 * len(polite), 8)
        tone.tags.append("有禮貌")
        tone.coaxing = True
    if praise := _hits(t, PRAISE):
        tone.delta += min(8 * len(praise), 16)
        tone.tags.append("稱讚")
        tone.coaxing = True
    if _hits(t, APOLOGY):
        tone.delta += 12
        tone.tags.append("道歉")
        tone.coaxing = True
    if insult := _hits(t, INSULT):
        tone.delta -= min(15 * len(insult), 30)
        tone.tags.append("罵人")
        tone.coaxing = False
    if _hits(t, URGE):
        tone.delta -= 5
        tone.tags.append("催促")
    if t.count("!") + t.count("！") >= 3:
        tone.delta -= 4
        tone.tags.append("大吼")
    if previous and t == previous.strip() and len(t) > 1:
        tone.delta -= 3
        tone.tags.append("一直重複")
    # 一句話最多 ±25：實測真模型時，一句「笨蛋白痴快點」就讓心情從 72 掉到 37，太難哄回來
    tone.delta = max(-MAX_TONE_DELTA, min(MAX_TONE_DELTA, tone.delta))
    return tone


class Mood:
    def __init__(self, value=65):
        self.value = float(value)
        self.last_reason = ""
        self.last_delta = 0
        self.lowest = self.value
        self.recovered_from_sulk = False   # 成就用：從鬧彆扭哄回開心
        self.turn_tags = []                 # 主人「這一句」的語氣標籤（每句指令重算，不會殘留到下一句）
        self.turn = {}                      # 這一句造成的心情變化，依來源分開：{"語氣": -15, "事件": +9}，HUD 用

    @property
    def tier(self):
        return next(t for t in TIERS if self.value >= t[0])

    @property
    def name(self):
        return self.tier[1]

    @property
    def emoji(self):
        return self.tier[2]

    @property
    def silliness_shift(self):
        return self.tier[3]

    @property
    def refuse_chance(self):
        return self.tier[4]

    def apply(self, delta, reason="", source=None):
        """改變心情；如果跨過等級門檻，回傳一個 mood 事件。source（"語氣"／"事件"）會記進 self.turn 給 HUD 顯示。"""
        if not delta:
            return []
        if reason:
            self.last_delta = delta
        before, old = self.name, self.value
        self.value = max(0.0, min(100.0, self.value + delta))
        if source:                        # 記實際的變化（已經 100 分時再 +3 不算）
            self.turn[source] = self.turn.get(source, 0) + (self.value - old)
        self.lowest = min(self.lowest, self.value)
        if reason:
            self.last_reason = reason
        after = self.name
        if after == before:
            return []
        if after == "開心" and self.lowest < 25:
            self.recovered_from_sulk = True
        msgs = {"開心": "💖 笨笨心情超好！", "普通": "🙂 笨笨心情恢復普通了。",
                "不爽": "💢 笨笨開始不爽了……", "鬧彆扭": "😤 笨笨在鬧彆扭！說話溫柔一點吧。"}
        return [{"type": "mood", "msg": msgs[after], "tier": after}]

    def apply_tone(self, tone):
        """每句指令一開始呼叫一次：換成這一句的語氣，並重新計算「這一句」的心情變化。"""
        self.turn_tags, self.turn = list(tone.tags), {}
        return self.apply(tone.delta, tone.describe(), source="語氣")

    def apply_events(self, events):
        out = []
        for e in events:
            d = EVENT_MOOD.get(e["type"])
            if d:
                out += self.apply(d, source="事件")
        return out

    def should_refuse(self, rng):
        return rng.random() < self.refuse_chance

    def prompt_text(self, react=False):
        """【你的心情】那一段。react=True（玩家剛下的指令，不是回饋回合）時，主人這句罵人就一定要回嘴。"""
        extra = PROMPTS[self.name]
        # 以前用 last_reason：罵過一次之後，後面每一句都還寫著「主人剛剛：罵人」，直到下一句有語氣標籤才換掉
        why = f"（主人這句話：{'、'.join(self.turn_tags)}）" if self.turn_tags else ""
        if self.name in ("不爽", "鬧彆扭") and self.last_delta > 0:
            # 實測：主人已經在好好說話了，模型卻還說「幹嘛這麼兇」→ 情緒要跟著最新的語氣軟化
            extra = "你之前被兇過、還有點不爽，但主人剛剛有好好說話，你氣消了一點：語氣可以傲嬌，不要再說主人兇。"
        if react and "罵人" in self.turn_tags:
            # 實測：罵一次「笨蛋」心情 65 → 50，還在「普通」這一級，PROMPTS 沒有任何指示 → 模型完全沒反應
            extra = (extra + "。" if extra else "") + INSULT_REACTION
        return f"{self.name}（{self.value:.0f}/100）{why}" + (f"。{extra}" if extra else "")

    def turn_text(self):
        """HUD 用：這一句的心情變化，語氣和事件分開（例如「這句：語氣 -15、事件 +9」）。沒變化回傳空字串。"""
        parts = [f"{k} {v:+.0f}" for k, v in self.turn.items() if round(v)]
        return "這句：" + "、".join(parts) if parts else ""
