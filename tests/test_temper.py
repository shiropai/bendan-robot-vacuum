"""v10.1 笨笨的脾氣：罵它之後不一定照做（程式決定、LLM 演出）。"""
import random

import pytest
from conftest import drive

from bendan.agent import Agent
from bendan.gameplay import Temper, analyze_tone, contrary_actions
from bendan.gameplay.mood import ACT_ANYWAY, COMPLY, CONTRARY, IGNORE, TEMPER_TEXT
from bendan.world import Game


class Always:
    """假的骰子：random() 固定回傳 r，choice() 固定挑第 pick 個。"""
    def __init__(self, r, pick=0):
        self.r, self.pick = r, pick

    def random(self):
        return self.r

    def choice(self, seq):
        return seq[self.pick]


def test_temper_chance_grows_with_scolding_and_resets_when_coaxed():
    t = Temper()
    assert t.decide(analyze_tone("往前走"), Always(0.0)) == COMPLY and t.grudge == 0  # 平常說話：機率 0
    assert t.decide(analyze_tone("笨蛋 往前走"), Always(0.29)) != COMPLY       # 罵一次：0.1 + 0.1 × 2 = 0.3
    assert t.grudge == 2
    t2 = Temper()
    assert t2.decide(analyze_tone("笨蛋 往前走"), Always(0.31)) == COMPLY
    t2.decide(analyze_tone("笨蛋 左轉"), Always(0.99))
    assert t2.grudge == 4 and t2.chance(True) == pytest.approx(0.5)            # 連罵兩次 → 一半機率鬧脾氣
    for _ in range(5):
        t2.decide(analyze_tone("白痴 快點左轉！！！"), Always(0.99))
    assert t2.grudge == 6 and t2.chance(True) == pytest.approx(0.7)            # 最多七成，還是有機會照做
    assert t2.decide(analyze_tone("左轉"), Always(0.25)) != COMPLY              # 氣還沒消：沒罵也可能不理你
    assert t2.grudge == 5
    assert t2.decide(analyze_tone("對不起，左轉"), Always(0.0)) == COMPLY and t2.grudge == 0   # 道歉馬上氣消
    t3 = Temper()
    t3.decide(analyze_tone("笨蛋 左轉"), Always(0.99))
    assert t3.decide(analyze_tone("請左轉"), Always(0.0)) == COMPLY and t3.grudge == 0


def test_temper_is_gentler_on_tutorial_levels():
    t = Temper()
    assert t.decide(analyze_tone("笨蛋 左轉"), Always(0.2), gentle=True) == COMPLY    # 0.3 × 0.5 = 0.15
    t = Temper()
    assert t.decide(analyze_tone("笨蛋 左轉"), Always(0.1), gentle=True) != COMPLY


def test_temper_mostly_still_complies_and_both_tantrums_show_up():
    rng, outcomes = random.Random(0), []
    for _ in range(300):
        t = Temper()
        outcomes.append(t.decide(analyze_tone("笨蛋 左轉"), rng))
    assert 0.6 < outcomes.count(COMPLY) / 300 < 0.8                            # 罵一次：大約七成照做
    assert outcomes.count(IGNORE) > 20 and outcomes.count(CONTRARY) > 20


def test_contrary_actions():
    rng = random.Random(0)
    acts, how = contrary_actions([{"op": "turn_left"}, {"op": "forward", "n": 2}, {"op": "vacuum_on"}], rng)
    assert [a["op"] for a in acts] == ["turn_right", "forward", "vacuum_off"] and "右" in how
    acts, how = contrary_actions([{"op": "forward", "n": 3}], rng)
    assert [a["op"] for a in acts] == ["turn_left", "turn_left", "forward"] and "掉頭" in how
    acts, how = contrary_actions([], rng)
    assert len(acts) == 4 and len({a["op"] for a in acts}) == 1 and "轉一圈" in how


def test_temper_prompt_replaces_act_anyway():
    agent, g, tone = Agent("silly"), Game(1), analyze_tone("笨蛋 左轉")
    calm = agent.build_messages(g, "笨蛋 左轉", tone=tone)[1]["content"]
    assert ACT_ANYWAY in calm and "【你的決定】" not in calm
    for kind in (IGNORE, CONTRARY):
        user = agent.build_messages(g, "笨蛋 左轉", tone=tone, temper=kind, temper_how="原地轉一圈抗議")[1]["content"]
        assert user.startswith(TEMPER_TEXT[kind].format(how="原地轉一圈抗議")) and ACT_ANYWAY not in user
        assert "回嘴" in user and ("原地轉一圈抗議" in user) == (kind == CONTRARY)
    serious = Agent("serious").build_messages(g, "笨蛋 左轉", tone=tone, temper=IGNORE)[1]["content"]
    assert "【你的決定】" not in serious
    fb = agent.build_messages(g, "笨蛋 左轉", feedback_events=[{"type": "moved", "msg": "走了"}], temper=IGNORE)
    assert "【你的決定】" not in fb[1]["content"]


def _force(session, outcome):
    session.temper.decide = lambda tone, rng, gentle=False: outcome


def test_ignore_keeps_doing_what_it_was_doing(session_factory):
    s = session_factory(1, "silly", feedback_rounds=0)
    s.apply("往前", {"actions": [{"op": "forward", "n": 4}], "say": "好", "ok": True}, kind="local")
    queue = list(s.game.queue)
    _force(s, IGNORE)
    pre = s.preprocess("笨蛋 左轉")
    res = s.think("笨蛋 左轉", None, pre["refuse"])
    assert res["temper"] == IGNORE
    events = s.apply("笨蛋 左轉", res)
    assert [e["type"] for e in events] == ["sulk"]
    assert list(s.game.queue) == queue and s.current is not None and s.current["command"] == "往前"
    h = s.history[-1]
    assert h["cmd"] == "笨蛋 左轉" and "😤 不理你" in h["flags"] and h["plan"] == "（假裝沒聽到）" and h["done"]
    assert "假裝沒聽到" in s.agent.memory.recent[-1]["cmd"]


def test_contrary_turns_the_other_way(session_factory):
    s = session_factory(1, "silly", feedback_rounds=0)
    facing = s.game.facing
    _force(s, CONTRARY)
    pre = s.preprocess("笨蛋 左轉")
    assert s.last_contrary == ([{"op": "turn_right"}], "把左右反過來做")
    res = s.think("笨蛋 左轉", None, pre["refuse"])
    assert res["contrary_plan"][0] == [{"op": "turn_right"}]
    res["actions"] = [{"op": "turn_right"}]                 # 模型自己先反過來也沒關係：用程式算好的
    events = s.apply("笨蛋 左轉", res)
    while s.busy():
        events += s.tick()
    assert any(e["type"] == "contrary" for e in events)
    assert s.game.facing == (facing + 1) % 4                                  # 叫它左轉，它右轉
    assert "🙃 唱反調" in s.history[-1]["flags"]


def test_stop_and_go_home_always_work_even_when_angry(session_factory):
    s = session_factory(1, "silly")
    _force(s, IGNORE)
    assert s.preprocess("停")["handled"]
    pre = s.preprocess("回充")
    assert pre["handled"] and s.game.queue


def test_no_tantrums_in_serious_mode_or_without_gameplay(session_factory):
    for s in (session_factory(1, "serious"), session_factory(1, "silly", gameplay=False)):
        _force(s, IGNORE)
        s.preprocess("笨蛋 左轉")
        assert s.last_temper == COMPLY and "temper" not in s.think("笨蛋 左轉")
