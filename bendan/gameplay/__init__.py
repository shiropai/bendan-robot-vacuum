"""玩法系統：讓「指揮笨笨」從技術展示變成真正的遊戲。

| 模組 | 玩法 |
|---|---|
| mood | 語氣分析：罵它會頂嘴、好好說話會撒嬌；`Temper`（v10.1）：罵它之後不一定照做（不影響分數；`Mood` 只留給評估的心情實驗） |
| scoring | 分數與星級評價（全部吸完／沒有受損／步數用不到一半） |
| incidents | 突發事件：寵物亂跑、打翻果汁、狗便便、門鈴 |
| achievements | 成就 |
| progress | 存檔與關卡解鎖 |
"""
from .achievements import ACHIEVEMENTS, check_achievements
from .incidents import IncidentDirector
from .mood import Mood, Temper, Tone, analyze_tone, contrary_actions, tone_prompt
from .progress import Progress
from .scoring import Scoreboard, star_checks, stars_text

__all__ = ["ACHIEVEMENTS", "IncidentDirector", "Mood", "Progress", "Scoreboard", "Temper", "Tone", "analyze_tone",
           "check_achievements", "contrary_actions", "star_checks", "stars_text", "tone_prompt"]
