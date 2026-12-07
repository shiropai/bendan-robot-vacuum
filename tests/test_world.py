import pytest

from bendan.world import CAMPAIGN, LEVELS, Game, check_level, run_to_end
from bendan.world.constants import BATTERY_COST
from bendan.world.mapgen import daily_level, random_level


def battery_game(level_id, battery=100, **kw):
    """v10 遊戲拿掉電量；引擎還留著（關卡寫 battery 才會開），這些測試直接打開它。"""
    g = Game(level_id, **kw)
    g.has_battery, g.battery_max, g.battery = True, float(battery), float(battery)
    return g


def test_no_battery_by_default():
    """v10：關卡沒有電量 → 不耗電、不會沒電、回充電座不會「充飽電」（但還是會修）。"""
    for lid in CAMPAIGN + ["daily"]:
        assert not Game(lid).has_battery
    g = Game(1)
    g.damage = 1
    g.set_plan([{"op": "forward", "n": 3}, {"op": "suck"}, {"op": "return_home"}])
    types = [e["type"] for e in run_to_end(g)]
    assert g.battery_pct == 100 and "charged" not in types and "low_battery" not in types
    assert g.pos == g.home and "dock_repair" in types and g.damage == 0


@pytest.mark.parametrize("level_id", list(LEVELS) + ["daily"])
def test_levels_are_solvable(level_id):
    assert check_level(level_id) == []


@pytest.mark.parametrize("seed", range(40))
def test_random_maps_are_solvable(seed):
    cfg = random_level(f"t{seed}")
    assert len({len(r) for r in cfg["map"]}) == 1
    assert check_level(f"random:t{seed}") == []


pytestmark = pytest.mark.usefixtures("small_maps")   # 規則測試用原始小地圖（v6 放大地圖另有測試）


def test_daily_is_deterministic():
    assert daily_level()["map"] == daily_level()["map"]


def test_campaign_order():
    assert CAMPAIGN == sorted(CAMPAIGN) and CAMPAIGN[0] == 0


def test_basic_moves_and_suck():
    g = Game(1)
    g.set_plan([{"op": "forward", "n": 1}, {"op": "turn_left"}, {"op": "forward", "n": 2}, {"op": "suck"}])
    events = run_to_end(g)
    assert [e["type"] for e in events] == ["cleaned"]
    assert g.pos == (3, 2) and g.n_cleaned == 1


def test_collision_interrupts_plan():
    g = Game(1)
    g.set_plan([{"op": "turn_left"}, {"op": "forward", "n": 9}, {"op": "suck"}])
    events = run_to_end(g)
    assert [e["type"] for e in events[-2:]] == ["collision", "damaged"]     # v8：撞到會受損（冒煙）
    assert not g.queue and g.damage == 1


def test_lego_is_consumed_and_interrupts():
    g = Game(1)            # 樂高在 (6, 6)
    g.pos, g.facing = (6, 5), 2
    g.set_plan([{"op": "forward", "n": 2}])
    events = run_to_end(g)
    assert "lego" in [e["type"] for e in events]
    assert (6, 6) not in g.objects and g.pos == (6, 6)


def test_poop_smears_dirt():
    g = Game(4)            # 起點 (2,4) 面東，便便在 (4,4)
    before = g.total_dirt
    g.set_plan([{"op": "forward", "n": 5}])
    events = run_to_end(g)
    assert "smeared" in [e["type"] for e in events]
    assert g.pos == (4, 4) and g.total_dirt > before and (4, 4) in g.dirt


def test_puddle_makes_robot_slip():
    g = Game(5)            # 水漬在 (3, 2)
    g.pos, g.facing = (2, 2), 1
    g.set_plan([{"op": "forward", "n": 1}])
    events = run_to_end(g)
    assert "slip" in [e["type"] for e in events]
    assert g.pos == (4, 2)


def test_suck_water_costs_battery():
    g = battery_game(5)
    g.pos, g.facing = (3, 2), 0     # 站在水漬上（面北，前方是牆）
    g.set_plan([{"op": "suck"}])
    events = run_to_end(g)
    assert events[0]["type"] == "suck_water"
    assert g.battery < g.battery_max - 10


def test_battery_runs_out_and_fails():
    g = battery_game(0)
    g.battery = 1.5
    g.set_plan([{"op": "forward", "n": 1}, {"op": "suck"}])
    events = run_to_end(g)
    types = [e["type"] for e in events]
    assert "out_of_battery" in types and "level_fail" in types
    assert g.failed == "out_of_battery" and g.over


def test_low_battery_warning_once():
    g = battery_game(0)
    g.battery = g.battery_max * 0.26
    g.set_plan([{"op": "turn_left"}] * 8)
    types = [e["type"] for e in run_to_end(g)]
    assert types.count("low_battery") == 1


def test_return_home_charges():
    g = battery_game(1)
    g.battery = 50
    g.set_plan([{"op": "return_home"}])
    types = [e["type"] for e in run_to_end(g)]
    assert g.pos == g.home and "charged" in types and g.battery == g.battery_max


def test_return_home_avoids_forbidden_room():
    g = Game(2)
    g.pos, g.facing = (7, 3), 1
    g.set_plan([{"op": "return_home"}])
    run_to_end(g)
    assert g.pos == g.home and g.violations == 0


def test_level_clear_requires_home_when_needed():
    g = Game(0)
    g.need_home = True
    g.dirt.clear()
    g.set_plan([{"op": "turn_left"}])
    run_to_end(g)
    assert not g.cleared
    g.set_plan([{"op": "return_home"}])
    types = [e["type"] for e in run_to_end(g)]
    assert g.cleared and "level_clear" in types


def test_over_game_ignores_steps():
    g = Game(0)
    g.fail("time_up", "x")
    g.set_plan([{"op": "forward", "n": 1}])
    assert g.step() == [] and g.pos == g.start[0]


def test_low_battery_warns_when_only_enough_to_get_home():
    """電池小的關卡：還沒到 25%，但電量只夠走回充電座時就要先警告（用 v6 放大後的地圖）。"""
    g = battery_game(5, battery=60, scale=2)
    far = max((p for p in g.floor_tiles() if g.find_path(p, g.home)), key=lambda p: len(g.find_path(p, g.home)))
    g.pos, g.facing = far, 3             # 離充電座最遠的角落
    d = g.home_distance()
    g.battery = d * BATTERY_COST["move"] + 6.1   # 高於 25%（轉一次 −0.2 後就只夠回家）
    g.set_plan([{"op": "turn_left"}])
    types = [e["type"] for e in run_to_end(g)]
    assert "low_battery" in types and g.low_battery and g.battery_pct > 25

def test_return_home_turns_vacuum_off():
    """v10（組員回報 #2）：開著吸塵說「回充」，回家路上不會順便吸、刷分。"""
    g = Game(1)
    g.set_plan([{"op": "vacuum_on"}, {"op": "return_home"}])
    events = run_to_end(g)
    assert not g.vacuum and any(e["type"] == "vacuum" and e.get("on") is False for e in events)
    assert g.pos == g.home and not any(e["type"] == "cleaned" for e in events)


def test_random_free_tile_is_reachable():
    """v10（組員回報 #9）：隨機挑的格子（灑果汁、貓被吸跑……）一定走得到。"""
    import random as _r
    g = Game(1)
    pocket = (g.w - 2, g.h - 2)                 # 用牆圍出一個走不到的角落
    for n in ((pocket[0] - 1, pocket[1]), (pocket[0], pocket[1] - 1)):
        g.walls.add(n)
    g.objects.pop(pocket, None)
    g.dirt.discard(pocket)
    rng = _r.Random(0)
    picks = {g.random_free_tile(rng) for _ in range(400)}
    assert pocket not in picks and None not in picks
    assert all(p in g.reachable_tiles() for p in picks)


@pytest.mark.parametrize("lid", CAMPAIGN + ["daily"])
def test_every_floor_tile_is_connected(lid):
    g = Game(lid)
    assert set(g.floor_tiles()) == g.reachable_tiles()
