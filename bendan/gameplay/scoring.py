"""計分與星級評價（v10：拿掉連擊、電量、心情、血壓）。

- 每吸掉一坨灰塵 +100；抓到小強、撿到零錢之類的彩蛋另外加分
- 出包（碰撞、踩樂高……）扣分；闖禁區、輾便便扣更多；天災（地震）不扣
- 分數最低 0（遊戲中也是）；新手關（不會爆炸的 0–2 關）受損不另外扣分，只扣碰撞本身
- 過關獎勵：基本分 + 省下的步數 + 低於標準指令數（par）的獎勵 + 毫髮無傷

星級（v10）：三個條件各一顆星，沒過關就是 0 顆。
    ⭐ 全部吸完（過關）  ⭐ 沒有受損（一次都沒壞）  ⭐ 步數用不到一半（上限的 50% 以內）
"""
from collections import Counter

from ..world.constants import INTERRUPT_EVENTS

PENALTY = {"entered_forbidden": -100, "smeared": -80, "sucked_cat": -50, "sucked_dog": -40, "damaged": -60,
           "exploded": -100}
DEFAULT_PENALTY = -30
BONUS = {"caught_roach": ("抓小強", 150), "cat_ride": ("貓咪計程車", 50), "toolbox": ("維修包", 50),
         "coin": ("撿到零錢", 50)}   # v8
NO_FAULT = {"quake"}          # 天災不扣分（但一樣會中斷動作、回報給笨笨）
STAR_RULES = [("cleared", "全部吸完"), ("no_damage", "沒有受損"), ("fast", "步數用不到一半")]


def star_checks(game, damaged):
    """三顆星各自有沒有拿到：[(鍵, 說明, True/False), ...]。damaged＝這關受損了幾次。"""
    cleared = game.cleared
    fast = bool(cleared and game.step_limit and game.steps * 2 < game.step_limit)
    ok = {"cleared": cleared, "no_damage": cleared and not damaged, "fast": fast}
    return [(k, label, bool(ok[k])) for k, label in STAR_RULES]


class Scoreboard:
    def __init__(self, gentle=False):
        self.score = 0
        self.gentle = gentle          # True＝新手關：受損不扣分
        self.breakdown = Counter()

    def _add(self, key, pts):
        before = self.score
        self.score = max(self.score + pts, 0)      # v10：分數最低 0（以前新手關撞一次牆就 -90）
        self.breakdown[key] += self.score - before

    def on_events(self, events):
        out = []
        for e in events:
            t = e["type"]
            if t == "cleaned":
                self._add("清掃", 100)
            elif t in BONUS:
                self._add(*BONUS[t])
                out.append({"type": "bonus", "msg": f"🎁 {BONUS[t][0]} +{BONUS[t][1]}"})
            elif t in NO_FAULT:
                continue
            elif t == "damaged" and self.gentle:
                continue
            elif t in INTERRUPT_EVENTS or t in PENALTY:
                self._add("出包", PENALTY.get(t, DEFAULT_PENALTY))
        return out

    def finalize(self, game, n_commands, damaged=0):
        """關卡結束時的結算。damaged＝這關受損了幾次。回傳 dict（星級、分數、明細）。"""
        par = game.cfg.get("par")
        cleared = game.cleared
        if cleared:
            self._add("過關", 300)
            if game.step_limit:
                self._add("省下的步數", 2 * max(game.step_limit - game.steps, 0))
            if par and n_commands < par:
                self._add("指令精簡", 40 * (par - n_commands))
            if game.fragile and not damaged and game.level_id != 0:
                self._add("毫髮無傷", 100)
        checks = star_checks(game, damaged)
        return {
            "level": game.level_id, "level_name": game.cfg["name"], "cleared": cleared, "failed": game.failed,
            "stars": sum(ok for _, _, ok in checks), "star_checks": checks,
            "score": max(self.score, 0), "breakdown": dict(self.breakdown),
            "n_commands": n_commands, "par": par, "violations": game.violations, "damaged": damaged,
            "steps": game.steps, "step_limit": game.step_limit,
        }


def stars_text(n, total=3):
    return "⭐" * n + "☆" * (total - n)
