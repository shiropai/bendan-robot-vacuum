"""v10：每一關都有步數上限（失敗只剩「爆炸」和「步數用完」）。關卡沒寫 `step_limit` 的，由程式估。

估法（`ideal_steps`）：從起點開始，每次用 BFS 去「最近的一坨灰塵」（貪婪，避開禁區與危險物），
把前進、轉彎、吸的微步驟加起來；這關要回充電座，再加上回家的路。這是「很會指揮的人」大概要走的步數。

上限（`auto_step_limit`）＝ 理想步數 × 倍率 ＋ 寬限，進位到 10：
- 倍率、寬限寫在關卡的 `step_budget`（預設 (3.2, 40)；新手關 (4.0, 40)）。新手關比較寬：真人指揮一定會繞路、多轉、撞到東西。
- 星級「步數用不到一半」：上限的一半 ≈ 理想步數的 1.6 倍＋20，要講得精準（或開吸塵一路吸過去）才拿得到。
- 突發事件（打翻果汁、狗便便）會多出灰塵，寬限就是留給這些的。
"""
import math

DEFAULT_BUDGET = (3.2, 40)


def _turns(facing, d):
    return {0: 0, 1: 1, 2: 2, 3: 1}[(d - facing) % 4]


def _walk(game, pos, facing, goal):
    """從 pos（面向 facing）走到 goal 要幾個微步驟、到達時的朝向。走不到回傳 (None, facing)。"""
    from .constants import DIRS
    path = game.find_path(pos, goal)
    if not path:
        return None, facing
    steps = 0
    for a, b in zip(path, path[1:]):
        d = DIRS.index((b[0] - a[0], b[1] - a[1]))
        steps += _turns(facing, d) + 1
        facing = d
    return steps, facing


def ideal_steps(game):
    """貪婪路線的總步數（去最近的灰塵 → 吸 → 下一坨……→ 要的話回充電座）。走不到的灰塵跳過。"""
    pos, facing, left, total = game.pos, game.facing, set(game.dirt), 0
    while left:
        best = None
        for d in left:
            n, f = _walk(game, pos, facing, d)
            if n is not None and (best is None or n < best[0]):
                best = (n, f, d)
        if best is None:
            break
        n, facing, pos = best
        total += n + 1                 # +1：吸
        left.discard(pos)
    if game.need_home and game.home:
        n, _ = _walk(game, pos, facing, game.home)
        total += n or 0
    return total


def auto_step_limit(game):
    """依關卡的 `step_budget`（倍率, 寬限）估步數上限；關卡設定 `step_budget: None` 就不限步數。"""
    budget = game.cfg.get("step_budget", DEFAULT_BUDGET)
    if not budget:
        return None
    k, slack = budget
    return int(math.ceil((ideal_steps(game) * k + slack) / 10.0) * 10)
