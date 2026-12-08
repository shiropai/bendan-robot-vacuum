"""實測遊玩 Bug 修復回歸測試（對應 bug.md）。"""
from pathlib import Path

import pytest

from bendan.agent.parsing import _S2T_DST, _S2T_SRC, parse_reply, to_traditional
from bendan.agent.prompts import ACTION_SPEC
from bendan.gameplay.scoring import Scoreboard
from bendan.render.hud import result_html
from bendan.session import NullLogger, Session
from bendan.ui import widget_mode
from bendan.world.constants import E
from bendan.world.game import Game
from bendan.world.levels import get_level

ROOT = Path(__file__).resolve().parent.parent
SCENE3D_JS = (ROOT / "bendan" / "ui" / "scene3d.js").read_text(encoding="utf-8")


# ---------- 1. LLM 輸出繁體化與 Prompt 規則 ----------

def test_to_traditional_fixes_playtest_leakage():
    assert to_traditional("往前一歩，吸塵服務到！") == "往前一步，吸塵服務到！"
    assert to_traditional("哇塞，你吼起來跟教练一樣耶！") == "哇塞，你吼起來跟教練一樣耶！"
    assert to_traditional("前方无障碍，前進三公尺！") == "前方無障礙，前進三公尺！"
    assert to_traditional("冲进卧室撞墙起烟") == "衝進臥室撞牆起煙"


def test_s2t_table_integrity():
    assert len(_S2T_SRC) == len(_S2T_DST)
    assert len(set(_S2T_SRC)) == len(_S2T_SRC)


def test_parse_reply_normalizes_say():
    raw = '{"actions": [{"op": "forward", "cm": 100}], "say": "前方无障碍，往前一歩！", "emotion": "開心"}'
    plan, errs = parse_reply(raw)
    assert errs == []
    assert plan["say"] == "前方無障礙，往前一步！"


def test_action_spec_clarifies_units_language_and_rules():
    assert "1 公尺＝100 公分＝2 步" in ACTION_SPEC
    assert "不要把「公尺」當成「步」" in ACTION_SPEC
    assert "日文漢字或夾雜英文" in ACTION_SPEC
    assert "設定禁區規則" in ACTION_SPEC


# ---------- 2. 計分與失敗結算畫面 ----------

def test_exploded_event_incurs_penalty():
    sb = Scoreboard()
    sb.on_events([E("cleaned", "吸")] * 3)        # v10 分數最低 0：先有 300 分，扣分才看得出來
    sb.on_events([E("collision", "撞牆"), E("damaged", "受損"), E("exploded", "爆炸")])
    assert sb.breakdown["出包"] < 0
    assert sb.breakdown["出包"] == -30 - 60 - 100


def test_result_html_hides_zero_breakdown_rows():
    s = Session(level_id=3, logger=NullLogger(), seed=1)
    s.game.fail("exploded", "爆炸")
    s.result = s.score.finalize(s.game, 6)                        # v10 拿掉了血壓、心情：結算只看關卡和指令數
    s.result["breakdown"]["出包"] = 0
    s.result["breakdown"]["清掃"] = 100
    out = result_html(s)
    assert "出包" not in out
    assert "+0" not in out
    assert "清掃" in out


# ---------- 3. L9 / L10 視野半徑與關卡說明一致（Bug 9）----------

def test_vision_modifiers_match_level_descriptions():
    from bendan.world.units import fmt_len

    s9 = Session(level_id=9, logger=NullLogger(), seed=1)
    vis9 = fmt_len(s9.game.cfg["vision"])
    mods9 = " ".join(txt for _, txt in s9.modifiers())
    assert vis9 in mods9
    assert vis9 in s9.game.cfg["new"]
    assert vis9 in s9.game.cfg["tip"]

    s10 = Session(level_id=10, logger=NullLogger(), seed=1)
    vis10 = fmt_len(s10.game.cfg["vision"])
    mods10 = " ".join(txt for _, txt in s10.modifiers())
    assert vis10 in mods10
    assert vis10 in s10.game.cfg["new"]


# ---------- 4. 錄影、機位鎖定與 UI 狀態清理 ----------

def test_scene3d_recording_fixes():
    # Bug 2: 換關／重來隱藏上一關的錄影下載條
    assert "if (recDone) recDone.style.display = 'none';" in SCENE3D_JS
    # Bug 4: 監視器非錄影狀態不顯示 ● REC，停止錄影還原原視角
    assert "(REC ? '● REC   CAM-' : '📹 LIVE   CAM-')" in SCENE3D_JS
    assert "if (R0.every > 0 && R0.cam0 && cam !== R0.cam0) setCam(R0.cam0, true);" in SCENE3D_JS
    # Bug 6: 支援鎖定機位（every === 0）與 toggleAutoCut
    assert "function setAutoCut(on)" in SCENE3D_JS
    assert "REC.every > 0 && now - REC.lastCut > REC.every" in SCENE3D_JS
    assert "toggleAutoCut:" in SCENE3D_JS
    assert "鎖定機位" in SCENE3D_JS
    # Bug 7: 使用十進位 MB 與瀏覽器一致
    assert "blob.size / 1000000" in SCENE3D_JS


def test_widget_mode_ui_and_cross_level_reset():
    # Bug 3 & Bug 6: 鎖定機位按鈕與 HUD 防重疊 CSS
    assert "data-act='rec-lock'" in widget_mode.WidgetGame._head_html.__code__.co_consts[1] or "rec-lock" in Path(widget_mode.__file__).read_text(encoding="utf-8")
    assert ".bd-cam-locked .bd-lockbtn" in widget_mode.GAME_CSS
    assert "text-overflow:ellipsis" in widget_mode.GAME_CSS
    assert "pointer-events:none" in widget_mode.GAME_CSS

    # Bug 2: 換關與返回主畫面會關閉成就／說明面板
    # （v10 沒有 📋 開關按鈕 btn_info 了：成就／說明在 ⚙️ 選單，由 _on_info 開關）
    pytest.importorskip("ipywidgets")
    ui = widget_mode.WidgetGame(level=1, mode="silly", tick=0.5, seed=1, tts=False)
    try:
        ui._on_info()
        assert ui.extra.value != ""
        assert ui.extra.layout.display == "block"
        ui._on_back(None)
        assert ui.extra.value == ""
        assert ui.extra.layout.display == "none"

        ui._on_info()
        ui._after_level_change()
        assert ui.extra.value == ""
        assert ui.extra.layout.display == "none"
    finally:
        ui.quit()


# ---------- 5. PR #10 風格版面、隱藏介面恢復、全螢幕 fallback 與迷因高度 ----------

def test_pr10_dropdown_menu_and_non_shrinking_back_button():
    # v10：⚙️ 選單不在標題列裡，是右上角獨立的 menu_html()；成就／說明是疊在畫面正中間的面板（不再看 children 順序）
    head = widget_mode.menu_html()
    assert "class='bd-menu'" in head and "data-act='menu'" in head
    assert "class='bd-menulist'" in head and "class='bd-mi" in head
    assert "data-act='rec-lock'" in head and "data-act='night'" in head and "data-act='hideui'" in head
    assert "flex-shrink:0!important" in widget_mode.GAME_CSS
    assert ".bd-menu-open .bd-menulist{display:block}" in widget_mode.GAME_CSS


def test_hideui_focus_recovery_and_showui_escape_hatch():
    loader = widget_mode._js_loader()
    assert "data-act='showui'" in loader and "👁️ 顯示介面 (H)" in loader
    assert ".bd-noui:not(.bd-noui-silent) .bd-showui{display:inline-flex}" in widget_mode.GAME_CSS
    assert "root.focus({ preventScroll: true })" in widget_mode.GAME_JS
    assert "document.addEventListener('keydown'" in widget_mode.GAME_JS
    assert "act === 'showui'" in widget_mode.GAME_JS


def test_fullscreen_css_fallback_and_meme_height():
    assert "root.requestFullscreen" in widget_mode.GAME_JS
    assert "root.classList.add('bd-fullview')" in widget_mode.GAME_JS
    assert "if (root.classList.contains('bd-menu-open')) { menu(false); return; }" in widget_mode.GAME_JS
    assert "memeSpr.position.y = 0.78;" in SCENE3D_JS


# ---------- 6. 第 4–10 關解鎖、返回選單按鈕可用性與彈出／拉回 3D 修復 ----------

def test_levels_4_to_10_unlocked_and_playable(tmp_path):
    from bendan.gameplay.progress import Progress
    p = Progress(path=tmp_path / "p.json", unlock_all=False)
    for lid in range(4, 11):
        assert p.is_unlocked(lid), f"Level {lid} should be unlocked without clearing prior levels"

    pytest.importorskip("ipywidgets")
    ui = widget_mode.WidgetGame(level=1, mode="silly", tick=0.5, progress=p, seed=1, tts=False)
    try:
        ui.dd_level.value = 4
        ui._on_start()
        assert ui.on_title is False
        assert ui.session.game.level_id == 4
    finally:
        ui.quit()


def test_returning_to_title_keeps_all_menu_buttons_enabled(tmp_path):
    from bendan.gameplay.progress import Progress
    pytest.importorskip("ipywidgets")
    p = Progress(path=tmp_path / "p.json", unlock_all=True)
    ui = widget_mode.WidgetGame(level=1, mode="silly", tick=0.5, progress=p, seed=1, tts=False)
    try:
        ui._on_start()
        assert ui.on_title is False
        ui._on_back()
        assert ui.on_title is True
        for btn in (ui.btn_play, ui.btn_test, ui.btn_settings, ui.btn_quit):
            assert btn.disabled is False
        assert ui.btn_settings.value is False
        assert ui.btn_test.value is False
    finally:
        ui.quit()


def test_popout_dock_resume_loop_and_ui_polish():
    title3d_js = (ROOT / "bendan" / "ui" / "title3d.js").read_text(encoding="utf-8")
    assert "resumeLoop: resumeLoop" in SCENE3D_JS
    assert "root.__bendan3d.resumeLoop()" in widget_mode.GAME_JS
    assert "win.setTimeout(done, 1500);" in title3d_js
    assert "if (cover3d) { cover3d.setPaused(true); cover3d.setPaused(false); }" in title3d_js
    assert ".bd-pill:active{animation:bdImpact .22s ease-out" in widget_mode.GAME_CSS
    assert ".bd-ttsbtn.mod-active{" in widget_mode.GAME_CSS
    assert "overflow-x:hidden!important" in widget_mode.GAME_CSS
    assert "top:54%" in widget_mode.GAME_CSS
