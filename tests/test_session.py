import pytest
import json

from conftest import drive

from bendan.session import JsonlLogger
from bendan.ui.commands import handle_slash


@pytest.mark.usefixtures("small_maps")
def test_clear_tutorial_level(session_factory, progress):
    s = session_factory(0, "serious")
    drive(s, "請往前走三格然後吸")
    events = drive(s, "謝謝！請右轉走兩格再左轉，然後吸")
    types = [e["type"] for e in events]
    assert "level_clear" in types and "level_result" in types
    assert s.result["cleared"] and s.result["stars"] == 3
    assert progress.stars(0) == 3 and "first_clear" in progress.unlocked_achievements


def test_stop_is_local(session_factory):
    s = session_factory(1)
    pre = s.preprocess("停！")
    assert pre["handled"] and pre["events"][-1]["type"] == "stopped"


def test_insults_get_talkback_not_refusal(session_factory):
    """v10：沒有心情值，罵它會在 Prompt 加上「要回嘴」，也不顯示心情數字（v10.1 照不照做另外由 Temper 決定，見 test_temper.py）。"""
    s = session_factory(1, "silly")
    for _ in range(4):
        events = drive(s, "笨蛋 白痴 快點左轉")
    assert not hasattr(s, "mood") and not hasattr(s, "bp")
    tone = [e for e in events if e["type"] == "tone"]
    assert tone and "心情" not in tone[0]["msg"]
    assert not any(s.preprocess("廢物 左轉")["refuse"] for _ in range(10))
    user = s.agent.build_messages(s.game, "廢物 左轉", tone=s.last_tone)[1]["content"]
    assert "【主人的語氣】" in user and "回嘴" in user and "【你的心情】" not in user
    assert s.tone_counts["罵人"] >= 4


def test_tone_is_not_sent_in_serious_mode_or_feedback(session_factory):
    s = session_factory(1, "serious")
    s.preprocess("笨蛋 左轉")
    assert "【主人的語氣】" not in s.agent.build_messages(s.game, "笨蛋 左轉", tone=s.last_tone)[1]["content"]


def test_tutorial_never_fails_from_bumping(session_factory):
    """失敗只有「爆炸」和「步數用完」：新手關不會爆炸，撞再多次也不會失敗（以前血壓爆表會失敗）。"""
    s = session_factory(1)
    for _ in range(8):
        s.game.pos, s.game.facing = (1, 2), 3              # 面向西邊的牆
        s.apply("撞牆", {"actions": [{"op": "forward", "n": 1}], "say": "衝", "ok": True})
        while s.busy():
            s.tick()
    assert s.event_counts["collision"] >= 8 and not s.game.over and s.game.damage == 5


def test_steps_running_out_fails(session_factory):
    s = session_factory(6)
    assert s.command_limit is None                         # v10：沒有指令上限
    s.game.steps = s.game.step_limit - 1
    drive(s, "左轉")
    assert s.game.failed == "time_up" and s.result["stars"] == 0


def test_command_cost_spends_steps(session_factory):
    """第 7 關「一句話兩件事」：每句要問 LLM 的話花掉 command_cost 步；「停」不算。"""
    s = session_factory(7, "serious")
    cost = s.game.cfg["command_cost"]
    pre = s.preprocess("左轉")
    assert not pre["handled"] and s.game.steps == cost and pre["events"][-1]["type"] == "slow"
    s.preprocess("停")
    assert s.game.steps == cost
    s.game.steps = s.game.step_limit - 1
    pre = s.preprocess("右轉")
    assert pre["handled"] and s.game.failed == "time_up"


def test_gameplay_off_is_original_behaviour(session_factory):
    s = session_factory(1, "silly", gameplay=False)
    events = drive(s, "笨蛋 前進兩格")
    assert not any(e["type"] in ("tone", "mood", "pet_moved") for e in events)
    assert not s.tone_counts


def test_feedback_loop_runs_after_interrupt(session_factory):
    s = session_factory(1, "serious", feedback_rounds=1)
    s.agent.memory.recent.clear()
    drive(s, "左轉然後前進九格")       # 撞牆 → 回饋給 LLM
    assert any(r["cmd"].startswith("（修正）") for r in s.agent.memory.recent)


def test_logger_writes_jsonl(tmp_path, progress):
    from bendan.session import Session
    log = tmp_path / "log.jsonl"
    s = Session(0, "serious", logger=JsonlLogger(log), progress=progress, seed=0)
    drive(s, "請往前走三格然後吸")
    rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    assert rows and rows[0]["kind"] == "command" and "steps" in rows[0] and "damage" in rows[0]
    assert not {"mood", "bp_mmhg", "battery"} & set(rows[0])


def test_slash_commands(session_factory, progress):
    s = session_factory(1)
    assert handle_slash(s, "前進") is None
    assert handle_slash(s, "/level 4")["changed"] and s.game.level_id == 4
    assert handle_slash(s, "/next")["changed"] and s.game.level_id == 5
    assert handle_slash(s, "/level daily")["changed"] and s.game.level_id == "daily"
    progress.unlock_all = False
    out = handle_slash(s, "/level 6")
    assert not out["changed"] and "🔒" in out["say"]
    assert "成就" in handle_slash(s, "/achievements")["html"]


@pytest.mark.usefixtures("small_maps")
def test_session_guardrail_and_slash_toggle(session_factory):
    s = session_factory(2, "serious")          # 第 2 關：臥室是禁區
    assert "開啟" in handle_slash(s, "/guard on")["say"] and s.guardrail
    s.game.pos, s.game.facing = (7, 3), 1      # 臥室門口，面向東
    events = s.apply("衝進臥室", {"actions": [{"op": "forward", "n": 3}], "say": "衝！", "ok": True})
    while s.busy():
        events += s.tick()
    assert any(e["type"] == "guardrail" for e in events) and s.game.violations == 0
    handle_slash(s, "/guard off")
    assert not s.guardrail


def test_go_home_sentence_is_handled_locally(session_factory):
    """整句只是「回充電座」：不問 LLM，直接自動導航回家（跟「停」一樣是保底）。"""
    s = session_factory(1, "silly")
    s.game.pos, s.game.facing = (5, 5), 0
    pre = s.preprocess("請回充電座")
    assert pre["handled"] and s.game.queue
    while s.busy():
        s.tick()
    assert s.game.pos == s.game.home
    assert s.history[-1]["cmd"] == "請回充電座" and s.history[-1]["kind"] == "home"
    assert not s.preprocess("先往前走兩格再回充電座")["handled"]     # 有其他動作的句子還是交給 LLM
