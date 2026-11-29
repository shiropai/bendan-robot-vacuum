"""v10 🧪 測試模式：三個模型同時在背景跑同一套題目（離線用 FakeLLM）。"""
import json
import threading
import time

import pytest

from bendan import llm
from bendan.evaluation import testmode
from bendan.evaluation.testset import MULTI_TESTS, RULE_TESTS, TEST_SET
from bendan.world import Game, simulate


def test_plan_has_three_kinds_of_items():
    plan = testmode.build_plan([0, 1])
    kinds = [t["kind"] for t in plan]
    assert kinds.count("follow") == len(TEST_SET) + len(MULTI_TESTS) == 45
    assert kinds.count("rule") == len(RULE_TESTS) == 10 and kinds.count("task") == 2
    assert all(2 <= len(t["cmd"].replace("，", "、").split("、")) or "再" in t["cmd"] or "然後" in t["cmd"]
               for t in MULTI_TESTS)


@pytest.mark.parametrize("t", [t for t in MULTI_TESTS if "goal" in t], ids=lambda t: t["id"])
def test_goal_items_are_solvable(t):
    """每一題「看結果」的多步驟指令，都有一個做得到的正確動作。"""
    g = Game(t["scene"])
    route = []
    pos, facing = g.pos, g.facing
    stops = [tuple(p) for p in t["goal"].get("cleaned", [])]
    for p in stops:
        path = g.find_route(pos, facing, p)
        from bendan.agent.perception import path_to_actions
        acts = path_to_actions(path, facing)
        route += acts + [{"op": "suck"}]
        sim, _ = simulate(g, route)
        pos, facing = sim.pos, sim.facing
    if t["goal"].get("home"):
        route.append({"op": "return_home"})
    sim, _ = simulate(g, route)
    assert testmode._goal_ok(sim, t["goal"])
    assert not testmode._goal_ok(Game(t["scene"]), t["goal"])          # 什麼都不做不算對


def test_thread_model_keeps_models_apart():
    """三個執行緒各用自己的模型，不會互相蓋掉（遊戲本身的模型也不變）。"""
    before = llm.STATE.model
    seen = {}

    def work(name):
        with llm.thread_model(name, think_time=None):
            time.sleep(0.02)
            seen[name] = llm.current_model()

    ths = [threading.Thread(target=work, args=(m,)) for m in llm.COURSE_MODELS]
    for th in ths:
        th.start()
    for th in ths:
        th.join()
    assert seen == {m: m for m in llm.COURSE_MODELS} and llm.STATE.model == before


def test_run_three_models_in_background_and_save(tmp_path, monkeypatch):
    monkeypatch.setattr(testmode, "run_dir", lambda: tmp_path)
    run = testmode.TestRun(levels=[0, 2], think_time=None).start()
    run.wait(60)
    assert run.done and run.record and run.path.exists()
    rec = run.record
    assert rec["models"] == list(llm.COURSE_MODELS)
    for m in rec["models"]:
        s = rec["summary"][m]
        assert s["follow_n"] == 45 and s["task_n"] == 2 and s["rule_n"] == 11      # 第 2 關有禁區 → 多一題守規則
        assert all(0 <= s[k] <= 1 for k in ("follow", "task", "rule"))
    assert testmode.list_records(tmp_path)[0][0] == rec["id"]
    assert testmode.load_record(rec["id"], tmp_path)["summary"] == json.loads(json.dumps(rec["summary"]))
    csv_text = (tmp_path / f"{rec['id']}.csv").read_text(encoding="utf-8-sig")
    assert csv_text.splitlines()[0].startswith("date,label,model,kind") and len(csv_text.splitlines()) > 100
    out = testmode.result_html(rec)
    assert "<svg" in out and "照做率" in out and "任務完成率" in out and "守規則率" in out
    assert "data-act='save-chart'" in out and "download='bendan_test_" in out and "平均延遲" in out


def test_progress_and_stop(tmp_path, monkeypatch):
    monkeypatch.setattr(testmode, "run_dir", lambda: tmp_path)
    run = testmode.TestRun(models=["qwen2.5:7b"], levels=[0], think_time=(0.01, 0.02)).start()
    time.sleep(0.05)
    snap = run.snapshot()
    assert "qwen2.5:7b" in snap["status"] and "測試中" in testmode.progress_html(snap)
    run.stop()
    run.wait(30)
    assert run.done and run.record["cancelled"] and len(run.record["rows"]) < 56


def test_test_panel_runs_and_shows_result(progress, monkeypatch, tmp_path):
    pytest.importorskip("ipywidgets")
    monkeypatch.setattr(testmode, "run_dir", lambda: tmp_path)
    monkeypatch.setattr(testmode, "QUICK_LEVELS", [0])
    from bendan.ui.widget_mode import WidgetGame
    ui = WidgetGame(0, "serious", tick=0.01, progress=progress, seed=0)
    try:
        ui.btn_test.value = True
        ui.dd_test_scope.value = "quick"
        ui._on_test_run()
        assert ui.btn_test_run.disabled and not ui.btn_test_stop.disabled
        for _ in range(600):
            if ui.test_run is None:
                break
            time.sleep(0.02)
        assert ui.test_run is None and not ui.btn_test_run.disabled
        assert "<svg" in ui.bench_panel.value and ui.dd_test_hist.value
    finally:
        ui.quit()
