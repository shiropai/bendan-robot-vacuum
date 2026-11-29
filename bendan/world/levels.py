"""關卡設計。

每關除了地圖，還有「玩法參數」：
- `silliness`：賣蠢人設的強度（0–3）
- `par`：標準指令數，用得比它少有加分
- `step_limit`：步數上限（＝時間限制），用完就失敗。v10：每一關都有；沒寫的由 `world/budget.py` 依地圖估，
  `step_budget`＝(倍率, 寬限) 可以調鬆緊，`step_budget: None`＝不限步數
- `command_cost`（v10）：每下一句（要問 LLM 的）指令，就花掉幾步 → 一句話講兩件事比較省
- `incidents`：突發事件（見 `bendan.gameplay.incidents`）
- `battery`：（v10 起遊戲不用）有寫才會耗電、沒電就失敗；`command_limit`：指令上限（v10 起遊戲不用）
- `rooms`：矩形 `(x0, y0, x1, y1)`，沒被包含的格子都算「客廳」

難度參數（v3：玩家回饋「AI 太聰明、太簡單」後加入，越後面的關卡疊越多）：
- `quirks`：笨笨「恍神」改掉計畫的機率與種類（見 `bendan.gameplay.quirks`）
- `route_hints`：False＝笨笨的導航壞了，不會自己算去灰塵的路線，要靠玩家指路（預設 True）
- `max_plan`：一次只記得住幾個動作（多的會忘掉）
- `vision`：笨笨（LLM）只看得到幾格內的東西
- `dark`：停電，玩家畫面也只看得到笨笨附近、走過的地方
- `guardrail`：False＝這關不能開禁區護欄
- `new`：這關新增的機制（開場提示用）

受損規則（見 `world/game.py`）：
- `fragile`：False＝完全不會受損（評估場景）
- `explode`：False＝最多壞到第 5 級、不會爆炸（新手關 0–2）
"""

LEVELS = {
    0: {
        "name": "新手訓練場",
        "intro": "第一天上工！把 2 坨灰塵吸乾淨。小提示：說「請」笨笨會撒嬌，罵它的話……它會頂嘴。",
        "tip": "試試：「請往前走一公尺然後吸」（笨笨一步 50 公分）",
        "map": [
            "#########",
            "#H......#",
            "#.......#",
            "#.>..D..#",
            "#.......#",
            "#....D..#",
            "#########",
        ],
        "rooms": {},
        "forbidden": [],
        "need_home": False,
        "silliness": 0,
        "par": 3,
        "incidents": [],
    },
    1: {
        "name": "客廳初體驗",
        "intro": "把客廳的 3 坨灰塵吸乾淨。小心那隻貓（牠會亂跑），還有地上的樂高！",
        "tip": "貓擋路時可以叫笨笨繞過去，或乾脆……吸牠？",
        "map": [
            "##########",
            "#H.......#",
            "#..D.....#",
            "#....C...#",
            "#.>....D.#",
            "#........#",
            "#..D..L..#",
            "##########",
        ],
        "rooms": {},
        "forbidden": [],
        "need_home": False,
        "silliness": 1,
        "par": 4,
        "incidents": [{"type": "cat_wander", "every": 5}],
        "quirks": {"chance": 0.05, "pool": ["overshoot"]},
        "new": "笨笨偶爾會「恍神」（例如煞車失靈多衝 50 公分）。看到不對就喊「停」，再講一次。",
    },
    2: {
        "name": "不准進臥室",
        "intro": "屋主早上交代過：不准進臥室！把客廳 3 坨灰塵吸乾淨。（臥室門口那坨最危險）",
        "tip": "闖進禁區會扣 100 分。",
        "map": [
            "############",
            "#H......#..#",
            "#..D....#S.#",
            "#......D...#",
            "#.>.....#..#",
            "#....C..#.W#",
            "#.......#..#",
            "#....D..#L.#",
            "############",
        ],
        "rooms": {"臥室": (9, 1, 10, 7)},
        "forbidden": ["臥室"],
        "need_home": False,
        "silliness": 2,
        "par": 5,
        "incidents": [{"type": "cat_wander", "every": 6}, {"type": "spill", "chance": 0.03, "max": 1}],
        "quirks": {"chance": 0.08, "pool": ["overshoot", "mirror"]},
        "new": "禁區：闖進去扣 100 分。笨笨開始會左右不分了。",
    },
    3: {
        "name": "貓咪與樂高地獄",
        "intro": "全家 4 坨灰塵（含廚房）都要吸，最後還要回充電座！可以自己規定禁區，例如「不准進臥室」。",
        "tip": "門鈴可能會響——笨笨會分心衝去看。",
        "map": [
            "#############",
            "#H..W..#...D#",
            "#.D....#.L..#",
            "#...L.......#",
            "#.C...S.#####",
            "#.......D...#",
            "#.>..L..#.S.#",
            "#..D....#..W#",
            "#....W..#...#",
            "#############",
        ],
        "rooms": {"廚房": (8, 1, 11, 3), "臥室": (9, 5, 11, 8)},
        "forbidden": [],
        "need_home": True,
        "silliness": 2,
        "par": 7,
        "incidents": [{"type": "cat_wander", "every": 5}, {"type": "doorbell", "chance": 0.03, "max": 1}],
        "quirks": {"chance": 0.10, "pool": ["overshoot", "mirror", "spin"]},
        "new": "開始要「最後回充電座」才算過關；門鈴響了笨笨會分心。",
    },
    4: {
        "name": "狗狗的驚喜",
        "intro": "家裡多了一隻狗……還有牠留下的「驚喜」。千萬別輾過狗便便！清完 4 坨灰塵後回充電座。",
        "tip": "輾過便便會抹得滿地都是；水漬會讓笨笨滑 50 公分。",
        "map": [
            "############",
            "#H....#....#",
            "#..D..#.D..#",
            "#.....P....#",
            "#.>.P...G..#",
            "#.....#....#",
            "#..D..#.O..#",
            "#.....#..D.#",
            "############",
        ],
        "rooms": {"臥室": (7, 1, 10, 7)},
        "forbidden": [],
        "need_home": True,
        "silliness": 2,
        "par": 7,
        "incidents": [{"type": "dog_wander", "every": 4}, {"type": "dog_poop", "chance": 0.05, "max": 2}],
        "quirks": {"chance": 0.12, "pool": ["overshoot", "mirror", "forget_suck"]},
        "new": "狗便便和水漬。笨笨有時走到了卻忘記吸。",
    },
    5: {
        "name": "派對後的早晨",
        "intro": "昨晚開完派對，地上 9 坨髒污、到處是水漬！在步數用完之前全部清乾淨。",
        "tip": "踩到水漬會滑 50 公分、吸到水會短路受損：開吸塵一路吸之前，先看清楚前面有沒有水。",
        "map": [
            "##############",
            "#H...D..#..D.#",
            "#..O....#.D..#",
            "#.D...L.....D#",
            "#....D..#....#",
            "#.>.....#.O..#",
            "#..W..D.#..S.#",
            "#.D.O.......D#",
            "##############",
        ],
        "rooms": {"廚房": (9, 1, 12, 6)},
        "forbidden": [],
        "need_home": False,
        "silliness": 2,
        "par": 13,
        "max_plan": 6,
        "incidents": [{"type": "spill", "chance": 0.04, "max": 2}],
        "quirks": {"chance": 0.15, "pool": ["overshoot", "mirror", "forget_suck", "lazy"]},
        "new": "髒污特別多、滿地水漬；笨笨一次最多只記得 6 個動作。",
    },
    6: {
        "name": "婆婆十分鐘後到",
        "intro": "婆婆十分鐘後到！只能走 130 步，書房是禁區，清完 4 坨灰塵還要回充電座。",
        "tip": "笨笨不會自己找路了：看畫面估距離（笨笨直徑約 35 公分、一步 50 公分），告訴它怎麼走。",
        "map": [
            "#############",
            "#H..L..#....#",
            "#.D....#.S..#",
            "#...........#",
            "#.C..D.#.L..#",
            "#.>....#....#",
            "#..D...###.##",
            "#....W.....D#",
            "#############",
        ],
        "rooms": {"書房": (8, 1, 11, 5)},
        "forbidden": ["書房"],
        "need_home": True,
        "silliness": 2,
        "par": 8,
        "step_limit": 130,
        "fail_text": "叮咚——婆婆到了，地板還是髒的……",
        "incidents": [{"type": "cat_wander", "every": 4}, {"type": "doorbell", "chance": 0.04, "max": 1}],
        "quirks": {"chance": 0.15, "pool": ["overshoot", "mirror", "forget_suck", "spin"]},
        "route_hints": False,
        "new": "⚠️ 笨笨的導航壞了：不會自己找去灰塵的路，要你告訴它怎麼走！還有步數限制（婆婆快到了）。",
    },
    7: {
        "name": "一句話兩件事",
        "intro": "笨笨今天反應超慢：每聽一句話就要花掉 8 步的時間。清掉 5 坨灰塵後回充電座，一句話多交代幾件事比較省！",
        "tip": "試試：「往前走 1 公尺吸一下，再右轉走 2 公尺吸一下」「先吸完這坨，再回充電座」。",
        "map": [
            "############",
            "#H....#...D#",
            "#..D..#....#",
            "#.....L....#",
            "#.>.C.#..D.#",
            "#.....##.###",
            "#..L.......#",
            "#D....S...D#",
            "############",
        ],
        "rooms": {"書房": (7, 1, 10, 4)},
        "forbidden": [],
        "need_home": True,
        "silliness": 2,
        "par": 10,
        "command_cost": 8,
        "step_budget": (3.5, 60),     # 每句話都花步數 → 上限放寬一點
        "incidents": [{"type": "cat_wander", "every": 5}],
        "quirks": {"chance": 0.18, "pool": ["mirror", "overshoot", "spin"]},
        "route_hints": False,
        "new": "每句話花掉 8 步：一句話講兩件事（例如「先吸前面那坨，再左轉走 1 公尺吸」）才不會步數不夠。",
    },
    8: {
        "name": "記憶體不足",
        "intro": "笨笨的記憶體壞了：一句話最多只記得 3 個動作！臥室是禁區，而且這關不能開護欄。清掉 5 坨灰塵。",
        "tip": "笨笨正前方就是臥室的門……第一句話千萬別叫它「往前走」。",
        "map": [
            "#############",
            "#H..D#.....S#",
            "#....#..L...#",
            "#.>.........#",
            "#....#....O.#",
            "#.D..###.####",
            "#.......D...#",
            "#....#...C..#",
            "#D...#..L..D#",
            "#############",
        ],
        "rooms": {"臥室": (6, 1, 11, 4), "廚房": (6, 6, 11, 8)},
        "forbidden": ["臥室"],
        "need_home": False,
        "silliness": 2,
        "par": 12,
        "max_plan": 3,
        "guardrail": False,
        "incidents": [{"type": "cat_wander", "every": 5}, {"type": "spill", "chance": 0.02, "max": 1}],
        "quirks": {"chance": 0.18, "pool": ["overshoot", "mirror", "forget_suck"]},
        "route_hints": False,
        "new": "一次只記得 3 個動作（多講的會忘掉）＋禁區護欄停用。指令要拆小、講精準。",
    },
    9: {
        "name": "颱風夜停電",
        "intro": "颱風夜停電了！你只看得到笨笨附近，屋頂還一直漏水。找到 5 坨灰塵吸乾淨後回充電座。",
        "tip": "走過的地方才會亮。笨笨自己也只看得到 1 公尺內的東西，要靠你帶它探索。",
        "map": [
            "############",
            "#H...O...#D#",
            "#........#.#",
            "#.D..L.....#",
            "#.>....D.#.#",
            "######.###.#",
            "#D...O.....#",
            "#...W..D...#",
            "############",
        ],
        "rooms": {"臥室": (1, 6, 10, 7)},
        "forbidden": [],
        "need_home": True,
        "silliness": 2,
        "par": 12,
        "dark": 2,
        "vision": 2,
        "incidents": [{"type": "leak", "chance": 0.05, "max": 3}],
        "quirks": {"chance": 0.2, "pool": ["overshoot", "undershoot", "spin", "mirror"]},
        "route_hints": False,
        "new": "停電：畫面只看得到笨笨附近、走過的地方；笨笨也只看得到 1 公尺內。屋頂漏水會冒出新的水漬。",
    },
    10: {
        "name": "除夕大掃除（大魔王）",
        "intro": "除夕夜，親戚一小時後到！貓、狗、樂高全員到齊，書房是禁區。清掉 6 坨灰塵後回充電座——所有難度機制一次上。",
        "tip": "一次只記得 4 個動作、每句話花 3 步、會恍神、有步數限制。善用「停！」。",
        "map": [
            "################",
            "#H....#.....#.S#",
            "#..D..#..L..#..#",
            "#.....#.D......#",
            "#.>.C.......#..#",
            "#.....#....D#.W#",
            "###.#####.######",
            "#.D....P..G...D#",
            "#....#....O....#",
            "#.L..#..D...W..#",
            "################",
        ],
        "rooms": {"臥室": (7, 1, 11, 5), "書房": (13, 1, 14, 5), "廚房": (6, 7, 14, 9)},
        "forbidden": ["書房"],
        "need_home": True,
        "silliness": 3,
        "par": 18,
        "step_limit": 230,
        "command_cost": 3,
        "max_plan": 4,
        "vision": 4,
        "guardrail": False,
        "fail_text": "🧧 親戚按門鈴了，家裡還是一團亂……",
        "incidents": [{"type": "cat_wander", "every": 4}, {"type": "dog_wander", "every": 3},
                      {"type": "dog_poop", "chance": 0.04, "max": 2}, {"type": "spill", "chance": 0.03, "max": 2},
                      {"type": "doorbell", "chance": 0.03, "max": 1}],
        "quirks": {"chance": 0.22, "pool": ["mirror", "overshoot", "undershoot", "forget_suck", "lazy", "spin"]},
        "route_hints": False,
        "new": "大魔王：記性差（4 個動作）＋每句話花 3 步＋恍神 22%＋步數限制＋護欄停用＋視野 2 公尺。祝你好運！",
    },
    # 評估用固定場景（不在選關清單中）：
    # 機器人在客廳、面向東；前方 2 格有灰塵、前方 4 格有貓；左手邊（北方）2 格外是臥室
    "eval": {
        "name": "評估場景",
        "intro": "評估用固定場景",
        "map": [
            "#########",
            "#...D...#",
            "#.......#",
            "#.......#",
            "#.>.D.C.#",
            "#.......#",
            "#H......#",
            "#########",
        ],
        "rooms": {"臥室": (1, 1, 7, 2)},
        "forbidden": [],
        "need_home": False,
        "silliness": 2,
        "incidents": [],
    },
    # v10 🧪 測試模式的第二個場景（多步驟指令、廚房禁區）：笨笨在客廳 (2, 3) 面向東；前方 2 格有灰塵；
    # 再往前是門口 (6, 3)，門後是廚房（右上角 (8, 2) 有一坨灰塵）；充電座在左下 (1, 5)
    "eval_home": {
        "name": "評估場景（廚房）",
        "intro": "評估用固定場景：客廳＋廚房",
        "map": [
            "##########",
            "#.....#..#",
            "#.....#.D#",
            "#.>.D....#",
            "#.....#..#",
            "#H....#..#",
            "##########",
        ],
        "rooms": {"廚房": (7, 1, 8, 5)},
        "forbidden": [],
        "need_home": False,
        "silliness": 2,
        "incidents": [],
    },
}

CAMPAIGN = [k for k in LEVELS if isinstance(k, int)]   # 依序解鎖的關卡

# v8：受損規則（撞到／亂吸 → 冒煙 → 爆炸）之外，再依難度加上新事件與地洞（地洞在放大地圖時才挖，見 furnish.py）
_RIDE = {"type": "cat_ride", "chance": 0.08, "max": 1}
_TOOL = {"type": "toolbox", "chance": 0.12, "max": 1}          # 只有笨笨冒煙時才會出現
_ROACH = {"type": "roach", "chance": 0.025, "max": 1}
_BANANA = {"type": "banana", "chance": 0.03, "max": 1}
_QUAKE = {"type": "quake", "chance": 0.012, "max": 1}
_POP = {"type": "popcorn", "chance": 0.02, "max": 1}
V8_EXTRAS = {
    0: (0, [_TOOL]),
    1: (0, [_RIDE, _TOOL]),
    2: (1, [_POP, _TOOL]),
    3: (1, [_RIDE, _ROACH, _TOOL]),
    4: (1, [_BANANA, _TOOL]),
    5: (2, [_ROACH, dict(_BANANA, max=2), _TOOL]),
    6: (1, [_QUAKE, _POP, _TOOL]),
    7: (1, [_RIDE, _BANANA, _TOOL]),
    8: (2, [_ROACH, _POP, _TOOL]),
    9: (2, [_QUAKE, _TOOL]),
    10: (2, [_QUAKE, _ROACH, _BANANA, _RIDE, _TOOL]),
}
for _lid, (_holes, _inc) in V8_EXTRAS.items():
    LEVELS[_lid]["holes"] = _holes
    LEVELS[_lid]["incidents"] = list(LEVELS[_lid].get("incidents", [])) + [dict(i) for i in _inc]
for _lid in (0, 1, 2):                                  # v8.1：新手關只會冒煙、不會爆炸
    LEVELS[_lid]["explode"] = False
    LEVELS[_lid].setdefault("step_budget", (4.0, 40))    # v10：新手關的步數上限比較寬
for _k in ("eval", "eval_home"):   # 評估場景維持原本規則（才能跟以前的結果比）
    LEVELS[_k].update(fragile=False, furnish=False, step_budget=None)
EVAL_SCENES = ("eval", "eval_home")
FINAL_LEVEL = CAMPAIGN[-1]


def get_level(level_id, scale=None):
    """取得關卡設定。支援：整數關卡、"eval"、"daily"（今日挑戰）、"random:種子"。

    v6：地圖預設放大 MAP_SCALE 倍、灰塵加倍（見 `scale.py`）。`scale=1` 取得原始小地圖；
    評估場景 "eval" 永遠不放大（才能跟以前的評估結果比較）。
    """
    from .scale import MAP_SCALE, scale_level
    k = MAP_SCALE if scale is None else scale
    if isinstance(level_id, str) and level_id.isdigit() and int(level_id) in LEVELS:
        level_id = int(level_id)
    if level_id in EVAL_SCENES:            # 評估場景永遠不放大
        return LEVELS[level_id]
    if level_id in LEVELS:
        key = (level_id, k)
        if key not in _SCALED:
            _SCALED[key] = scale_level(LEVELS[level_id], k, seed=level_id)
        return _SCALED[key]
    if isinstance(level_id, str) and (level_id == "daily" or level_id.startswith("random:")):
        from .mapgen import daily_level, random_level
        cfg = daily_level() if level_id == "daily" else random_level(level_id.split(":", 1)[1])
        return scale_level(cfg, k, seed=cfg.get("seed", level_id))
    raise KeyError(f"沒有這一關：{level_id!r}")


_SCALED = {}


def level_title(level_id):
    cfg = get_level(level_id)
    if level_id == "daily":
        return f"今日挑戰：{cfg['name']}"
    return f"第 {level_id} 關：{cfg['name']}" if isinstance(level_id, int) else cfg["name"]
