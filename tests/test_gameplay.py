import random
from collections import Counter

from bendan.gameplay import (IncidentDirector, Mood, Progress, Scoreboard, analyze_tone, check_achievements,
                             tone_prompt)
from bendan.world import Game


def test_tone_polite_praise_apology():
    t = analyze_tone("請往前走，謝謝")
    assert t.delta > 0 and "有禮貌" in t.tags and t.coaxing
    t = analyze_tone("對不起啦，你最棒了")
    assert {"稱讚", "道歉"} <= set(t.tags) and t.coaxing


def test_tone_insult_and_shouting():
    t = analyze_tone("笨蛋快點前進！！！")
    assert t.delta < -15 and not t.coaxing
    assert {"罵人", "催促", "大吼"} <= set(t.tags)


def test_tone_prompt_talks_back_but_still_acts():
    """v10：罵它只會頂嘴（台詞），actions 還是照做；好好說話會撒嬌；沒有語氣標籤就不加這段。"""
    txt = tone_prompt(analyze_tone("笨蛋往前走"))
    assert "回嘴" in txt and "照主人的指令做" in txt
    assert "撒嬌" in tone_prompt(analyze_tone("請往前走"))
    assert tone_prompt(analyze_tone("往前走")) == "" and tone_prompt(None) == ""


def test_robot_name_is_not_an_insult():
    assert "罵人" not in analyze_tone("笨笨往前走").tags


def test_tone_nagging():
    assert "一直重複" in analyze_tone("左轉", previous="左轉").tags


def test_mood_tiers_and_events():
    m = Mood(55)
    assert m.name == "普通" and m.silliness_shift == 0
    ev = m.apply(-40, "罵人")
    assert m.name == "鬧彆扭" and ev and ev[0]["tier"] == "鬧彆扭"
    m.apply_events([{"type": "charged"}] * 20)
    assert m.name == "開心" and m.recovered_from_sulk


def test_refuse_chance_only_when_upset():
    rng = random.Random(0)
    assert not any(Mood(90).should_refuse(rng) for _ in range(100))
    assert sum(Mood(5).should_refuse(rng) for _ in range(200)) > 50


def test_scoreboard_no_combo():
    """v10 拿掉連擊：每坨灰塵固定 +100，出包扣分，不會有 combo 事件。"""
    s = Scoreboard()
    out = s.on_events([{"type": "cleaned"}, {"type": "cleaned"}, {"type": "cleaned"}])
    assert s.score == 300 and out == []
    s.on_events([{"type": "lego"}])
    assert s.score == 270 and not hasattr(s, "combo")


def test_stars_cleared_no_damage_half_steps():
    """v10 星級：全部吸完、沒有受損、步數用不到一半，各一顆；沒過關 0 顆。"""
    g = Game(0)
    assert g.step_limit and g.step_limit > 20          # 每一關都有步數上限（新手關比較寬）
    r = Scoreboard().finalize(g, n_commands=2)
    assert r["stars"] == 0 and not r["cleared"]
    g.cleared = True
    g.steps = g.step_limit // 2 - 1
    r = Scoreboard().finalize(g, n_commands=2)
    assert r["stars"] == 3 and [ok for *_, ok in r["star_checks"]] == [True, True, True]
    r = Scoreboard().finalize(g, n_commands=2, damaged=1)
    assert r["stars"] == 2 and dict((k, ok) for k, _, ok in r["star_checks"])["no_damage"] is False
    g.steps = g.step_limit // 2 + 1
    r = Scoreboard().finalize(g, n_commands=2, damaged=1)
    assert r["stars"] == 1
    assert "best_combo" not in r and "bp_peak_mmhg" not in r


def test_spill_adds_dirt():
    g = Game(0)
    d = IncidentDirector([{"type": "spill", "chance": 1.0, "max": 2}], random.Random(1))
    g.steps = 1
    total = g.total_dirt
    assert d.on_step(g)[0]["type"] == "spill"
    d.on_step(g)
    assert d.on_step(g) == []           # 超過 max 就不再觸發
    assert g.total_dirt == total + 2


def test_doorbell_only_when_busy_and_interrupts():
    g = Game(1)
    d = IncidentDirector([{"type": "doorbell", "chance": 1.0, "max": 1}], random.Random(1))
    assert d.on_step(g) == []
    g.set_plan([{"op": "forward", "n": 5}])
    ev = d.on_step(g)
    assert ev[0]["type"] == "doorbell" and len(g.queue) == 2


def test_pets_wander_but_never_onto_robot():
    g = Game(1)
    d = IncidentDirector([{"type": "cat_wander", "every": 1}], random.Random(3))
    for i in range(1, 60):
        g.steps = i
        d.on_step(g)
        assert g.objects.get(g.pos) is None and len(g.pets("cat")) == 1


def test_dog_poop_needs_dog():
    d = IncidentDirector([{"type": "dog_poop", "chance": 1.0}], random.Random(0))
    assert d.on_step(Game(1)) == []
    g = Game(4)
    poops = sum(o == "poop" for o in g.objects.values())
    d.on_step(g)
    assert sum(o == "poop" for o in g.objects.values()) == poops + 1


def test_achievements():
    checks = [("cleared", "全部吸完", True), ("no_damage", "沒有受損", True), ("fast", "步數用不到一半", True)]
    stats = {"events": Counter(sucked_cat=2), "tones": Counter(), "level_id": 1, "total_dirt": 3,
             "result": {"cleared": True, "stars": 3, "n_commands": 2, "failed": None, "star_checks": checks}}
    got = {a["id"] for a in check_achievements(stats, Counter(lego=5))}
    assert {"first_clear", "three_stars", "gentle", "one_liner", "speedy", "cat_vacuum", "lego_victim"} <= got
    assert "talkback" not in got
    stats["tones"] = Counter({"罵人": 1})
    assert "talkback" in {a["id"] for a in check_achievements(stats, Counter())}
    from bendan.gameplay.achievements import BY_ID
    assert not {"coaxer", "combo3", "bp_max", "dead_battery"} & set(BY_ID)
    assert BY_ID["rebel"]["name"] == "叛逆期"              # v10.1：改成「罵到它鬧脾氣」
    assert "rebel" not in got
    stats["events"] = Counter(sulk=1)
    assert "rebel" in {a["id"] for a in check_achievements(stats, Counter())}
    assert "first_clear" not in {a["id"] for a in check_achievements(stats, Counter(), already={"first_clear"})}


def test_progress_unlock_and_roundtrip(tmp_path):
    p = Progress(path=tmp_path / "p.json")
    assert p.is_unlocked(0) and p.is_unlocked(1) and not p.is_unlocked(2) and p.is_unlocked("daily")
    p.record({"level": 1, "cleared": True, "stars": 2, "score": 500, "n_commands": 4}, Counter(lego=1))
    q = Progress(path=tmp_path / "p.json")
    assert q.is_unlocked(2) and q.stars(1) == 2 and q.totals["lego"] == 1 and q.total_stars == 2


def test_tone_delta_is_capped():
    from bendan.gameplay.mood import MAX_TONE_DELTA
    assert analyze_tone("笨蛋白痴廢物智障快點！！！").delta == -MAX_TONE_DELTA
    assert analyze_tone("請謝謝對不起你好棒好厲害好乖").delta == MAX_TONE_DELTA


def test_mood_prompt_softens_after_kind_words():
    m = Mood(45)
    m.apply(-10, "罵人")
    assert m.name == "不爽" and "語氣很差" in m.prompt_text()
    m.apply(+8, "有禮貌")
    assert m.name == "不爽" and "氣消了一點" in m.prompt_text()


def test_pick_quote_prefers_talkback_and_feedback():
    from bendan.session import pick_quote
    quotes = [{"say": "前進！", "emotion": "得意"},
              {"say": "撞到貓不是我的錯啦", "emotion": "委屈", "kind": "feedback"},
              {"say": "罵我笨？你才笨", "emotion": "生氣", "insulted": True}]
    assert pick_quote(quotes) == "罵我笨？你才笨"
    assert pick_quote(quotes[:2]) == "撞到貓不是我的錯啦"
    assert pick_quote([]) == ""


def test_score_never_negative_and_gentle_tutorial():
    """v10（組員回報 #4）：分數最低 0；新手關受損不另外扣分。"""
    s = Scoreboard()
    s.on_events([{"type": "collision"}, {"type": "damaged"}])
    assert s.score == 0
    s.on_events([{"type": "cleaned"}, {"type": "collision"}, {"type": "damaged"}])
    assert s.score == 10                         # 100 − 30 − 60
    t = Scoreboard(gentle=True)
    t.on_events([{"type": "cleaned"}, {"type": "collision"}, {"type": "damaged"}])
    assert t.score == 70                         # 新手關：只扣碰撞的 30
