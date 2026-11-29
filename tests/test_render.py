"""俯視 SVG（文字模式用）、HUD、3D 遊戲視窗（不需要瀏覽器的部分）。"""
import json
import time

import pytest
from conftest import drive

from bendan.render import facing_text, history_html, hud_html, render_svg, side_html
from bendan.world import CAMPAIGN, Game


@pytest.mark.parametrize("level_id", CAMPAIGN + ["daily"])
def test_svg_renders_every_level(level_id):
    svg = render_svg(Game(level_id), thinking=True, mood="不爽", emotion="生氣")
    assert svg.startswith("<svg") and svg.endswith("</svg>") and "viewBox" in svg
    assert "data-proj='top'" in svg and "iso" not in svg          # v8：2.5D 等角視角已移除


@pytest.mark.usefixtures("small_maps")
def test_no_floor_numbers_or_side_labels_and_facing_text():
    """v7：地板不再標 1 2 3…、也沒有「左／右／後」字樣（看笨笨的箭頭就知道朝向）。"""
    g = Game(0)                      # 起點 (2,3) 面東，前方 5 格空地
    svg = render_svg(g)
    assert ">左<" not in svg and ">右<" not in svg and ">後<" not in svg and ">1<" not in svg
    assert facing_text(g).startswith("面向東") and "前方是牆壁" in facing_text(g) and "格" not in facing_text(g)


def test_top_view_draws_furniture():
    g = Game(3)
    assert g.furniture and "🛋️" in render_svg(g) or "📚" in render_svg(g)


def test_end_banner_and_fog():
    g = Game(0)
    g.cleared = True
    assert "CLEAR" in render_svg(g)
    assert "#23263a" in render_svg(Game(9))        # 停電關有黑色迷霧


def test_hud_puts_history_under_bubble(session_factory):
    s = session_factory(1, "serious")
    drive(s, "請往前走兩格")
    page = hud_html(s, "好", [])
    assert page.index("笨笨：") < page.index("指令紀錄") < page.index("面向")
    assert "請往前走兩格" in history_html(s) and "data-cmd" in history_html(s)
    assert "面向" in side_html(s)


def test_widget_game_window_smoke(progress):
    pytest.importorskip("ipywidgets")
    from bendan.ui.widget_mode import WidgetGame
    ui = WidgetGame(0, "serious", tick=0.01, progress=progress, seed=0)
    try:
        assert "bendan-game" in ui.box._dom_classes and "new Function" in ui.js.value
        ui._take_input("請往前走三格然後吸")
        for _ in range(300):
            if ui.future is None and not ui.session.busy() and ui.session.history and ui.session.history[-1]["done"]:
                break
            time.sleep(0.01)
        assert ui.session.history[-1]["cmd"] == "請往前走三格然後吸"
        ui._render(force=True)
        assert "請往前走三格然後吸" in ui.side.value and "<svg" not in ui.board.value     # v8：只有 3D；v10：紀錄在 📜 面板
        st = json.loads(ui.board.value.split("class='bd-state'>")[1].split("</script>")[0])
        assert (st["robot"]["x"], st["robot"]["y"]) == ui.session.game.pos and "furniture" not in st
        static = json.loads(ui.board_static.value.split("class='bd-static'>")[1].split("</script>")[0])
        assert "furniture" in static and static["skey"] == st["skey"]           # v10：地圖另外送、一關一次
        assert "bd-assets" in ui.assets3d.value and not hasattr(ui, "btn_view")
        bot = json.loads(ui.botw.value.split("'bd-botjs'>")[1].split("</script>")[0])
        assert (bot["x"], bot["y"]) == ui.session.game.pos and bot["tts"] and bot["sayN"] >= 2
    finally:
        ui.quit()
    assert ui.cmd.disabled and "window.close" in ui.head.value


def test_scene_state_for_3d():
    import json

    from bendan.render.scene import scene_html, scene_state
    g = Game(9)                                   # 停電關：看不到的東西不能送出去
    st = scene_state(g, mood="開心", emotion="得意")
    assert st["robot"]["x"] == g.pos[0] and st["robot"]["facing"] == g.facing and st["robot"]["emotion"] == "😎"
    assert all(g.visible((x, y)) for x, y in st["dirt"]) and len(st["dirt"]) < len(g.dirt)
    assert any(t[3] == 0 for t in st["tiles"]) and "aids" not in st
    html = scene_html(Game(0))
    data = html.split("class='bd-static'>")[1].split("</script>")[0]
    assert json.loads(data)["w"] == Game(0).w
    assert "bd-static" not in scene_html(Game(0), static=False)


def test_static_scene_is_sent_once_per_map(progress):
    """v10 只傳變動的狀態：笨笨走動時只有小的動態 JSON 在變；停電關看到新格子才重送地圖。"""
    pytest.importorskip("ipywidgets")
    from bendan.render.scene import static_key
    from bendan.ui.widget_mode import WidgetGame
    ui = WidgetGame(1, "serious", tick=0.01, progress=progress, seed=0)
    try:
        ui._render(force=True)
        first, dyn = ui.board_static.value, ui.board.value
        assert len(dyn) < len(first) / 4
        with ui.session.lock:
            ui.session.game.pos = ui.session.game.front()
        ui._render(force=True)
        assert ui.board_static.value == first and ui.board.value != dyn
    finally:
        ui.quit()
    g = Game(9)                                    # 停電關
    k = static_key(g)
    g.seen.add((0, 0))
    assert static_key(g) != k


def test_view_command_explains_3d_only(session_factory):
    from bendan.ui.commands import handle_slash
    s = session_factory(0)
    assert "3D" in handle_slash(s, "/view")["say"] and s.view == "3d"


def test_3d_asset_bundle_has_furniture_and_pets():
    import json

    from bendan.render.assets3d import asset_bundle_json, assets_html
    d = json.loads(asset_bundle_json().replace("<\\/", "</"))
    assert {"loungeSofa", "kitchenFridge", "toilet", "rugRectangle"} <= set(d["furniture"])
    assert all(v["obj"].lstrip().startswith(("#", "mtllib", "o ", "v ")) for v in d["furniture"].values())
    assert set(d["pets"]) == {"cat", "dog"} and "bd-assets" in assets_html()


def test_scene3d_js_is_embedded_in_game_window():
    from bendan.ui.widget_mode import SCENE3D_JS, _js_loader
    assert "FURN_MODELS" in SCENE3D_JS and "WALL_H = 2.4" in SCENE3D_JS and "/*SCENE3D*/" not in _js_loader()


def test_scene3d_models_cover_every_furniture_key():
    """v8：furnish.py 會擺的每一種家具，3D 都要有對應的模型（而且模型檔真的存在）。"""
    import re

    from bendan.render.assets3d import ASSET_DIR
    from bendan.ui.widget_mode import SCENE3D_JS
    from bendan.world.furnish import NAMES
    block = SCENE3D_JS.split("var FURN_MODELS = {")[1].split("};")[0]
    keys = set(re.findall(r"(\w+): \[\[", block))
    assert set(NAMES) <= keys
    for name in set(re.findall(r"'(\w+)'", block)):
        assert (ASSET_DIR / "furniture" / f"{name}.obj").exists(), name


def test_widget_title_screen_start_and_back(progress):
    """v10 主畫面：封面＋大標題、左邊四顆按鈕（遊戲／測試／設定／結束）；選關在 ⚙️ 設定裡；遊戲中左上「⬅ 返回」。"""
    pytest.importorskip("ipywidgets")
    from bendan.ui.widget_mode import WidgetGame
    ui = WidgetGame(0, "serious", tick=0.01, progress=progress, seed=0)
    try:
        assert ui.on_title and ui.title_screen.layout.display == "flex" and ui.game_screen.layout.display == "none"
        assert "bd-cover-main" in ui.cover.value and "data:image/jpeg;base64," in ui.cover.value
        assert "bd-version" in ui.cover.value and "開啟遊戲視窗" in ui.launch.value
        assert [b.description for b in (ui.btn_play, ui.btn_test, ui.btn_settings, ui.btn_quit)] == \
            ["🎮 遊戲", "🧪 測試", "⚙️ 設定", "結束"]
        assert ui.dd_level in ui.settings_panel.children and ui.settings_panel.layout.display == "none"
        ui.btn_settings.value = True
        assert ui.settings_panel.layout.display == "flex"
        assert not hasattr(ui, "btn_next") and not hasattr(ui, "tb_mode")   # 遊戲中不能選關；玩家只有賣蠢模式
        ui.dd_level.value = 2
        assert "第 2 關" in ui.level_info.value and ui.session.game.level_id == 0   # 選了還沒開始
        ui._on_start(None)
        assert not ui.on_title and ui.session.game.level_id == 2 and ui.game_screen.layout.display == "flex"
        assert ui.settings_panel.layout.display == "none"
        assert "data-act='back'" in ui._head_html()                           # 左上：返回
        for act in ("cam", "quality", "stats", "rec", "fullscreen", "reset", "log", "info", "home", "tts"):
            assert f"data-act='{act}'" in ui.menu.value, act                  # 右上 ⚙️ 選單
        ui._render(force=True)
        assert "受損" in ui.status.value or "完好" in ui.status.value
        assert "bd-dlg" in ui.bubble.value
        ui._take_input("/level 5")
        assert ui.session.game.level_id == 2 and "返回" in ui.say            # 遊戲中打指令也不能換關
        ui.act_in.value = json.dumps({"a": "info", "id": 1})                  # HTML 按鈕 → Python
        assert ui.extra.layout.display == "block" and "成就" in ui.extra.value
        ui.act_in.value = json.dumps({"a": "close-extra", "id": 2})
        assert ui.extra.layout.display == "none"
        ui.act_in.value = json.dumps({"a": "back", "id": 3})
        assert ui.on_title and ui.title_screen.layout.display == "flex"
    finally:
        ui.quit()


def test_result_card_shows_after_level_ends(progress):
    """過關或失敗：正中間跳出結算卡片，有「再玩一次」和「回主畫面」。"""
    pytest.importorskip("ipywidgets")
    from bendan.ui.widget_mode import WidgetGame
    ui = WidgetGame(0, "serious", tick=0.01, progress=progress, seed=0)
    try:
        ui._on_start(None)
        ui.session._absorb(ui.session.game.fail("time_up", "測試：時間到"))
        ui._render(force=True)
        assert ui.result.layout.display == "block" and "data-act='reset'" in ui.result.value
        assert "data-act='back'" in ui.result.value and "步數用完" in ui.result.value
        assert "沒有受損" in ui.result.value and "步數用不到一半" in ui.result.value
        ui.act_in.value = json.dumps({"a": "reset", "id": 1})
        ui._render(force=True)
        assert ui.result.layout.display == "none" and not ui.session.game.over
    finally:
        ui.quit()


def test_hud_has_no_mood_bp_battery_or_combo(session_factory):
    """v10：畫面上不顯示心情、血壓、電量、連擊（罵它只會頂嘴）。"""
    from bendan.render.hud import meters_html, status_chips_html, status_line
    s = session_factory(0, "silly")
    drive(s, "笨蛋，往前走三格然後吸")
    out = meters_html(s) + status_chips_html(s) + status_line(s)
    for word in ("心情", "血壓", "電量", "連擊", "mmHg"):
        assert word not in out, word
    assert "受損" in out and "步" in out


def test_robot_stops_to_listen_while_the_model_thinks(progress):
    """新計畫是照下指令那一刻的位置算的：模型在想的時候笨笨不能照舊計畫繼續走，不然新計畫會從錯的位置開始（走到乾淨的地方空吸）。"""
    pytest.importorskip("ipywidgets")
    from concurrent.futures import Future

    from bendan.ui.widget_mode import WidgetGame
    ui = WidgetGame(1, "serious", tick=0.01, progress=progress, seed=0)
    try:
        s = ui.session
        s.apply("往前", {"actions": [{"op": "forward", "n": 6}], "say": "好", "ok": True, "format_ok": True,
                         "raws": [], "latency": 0}, kind="local")
        pending = Future()                              # 模型還在想
        ui.future_info = {"command": "去吸左邊那坨", "kind": "command", "depth": 0}
        ui.future = pending
        time.sleep(0.03)
        pose = (s.game.pos, s.game.facing, s.game.steps)
        time.sleep(0.15)                                 # 十幾個 tick
        assert (s.game.pos, s.game.facing, s.game.steps) == pose and s.busy()
        pending.set_result({"actions": [], "say": "好", "ok": True, "format_ok": True, "raws": [], "latency": 1.2})
        for _ in range(100):
            if ui.future is None:
                break
            time.sleep(0.01)
        assert ui.future is None and not ui._listening()
    finally:
        ui.quit()


def test_record_button_and_director_are_wired(progress):
    """🎬 錄影：按鈕在遊戲右上角；錄影時導播輪流用四個機位；字幕要的資料（主人指令、關卡名稱）有送到前端。"""
    pytest.importorskip("ipywidgets")
    from bendan.ui.widget_mode import SCENE3D_JS, WidgetGame
    for key in ("toggleRec", "captureStream", "MediaRecorder", "CUT_ORDER = ['follow', 'cctv', 'eye', 'top']", "recFrame"):
        assert key in SCENE3D_JS, key
    ui = WidgetGame(1, "serious", tick=0.01, progress=progress, seed=0)
    try:
        assert "data-act='rec'" in ui.menu.value and "🎬 錄影" in ui.menu.value
        assert "toggleRec" in ui.js.value and "bd-recording" in ui.js.value
        ui._take_input("往前走 1 公尺")
        for _ in range(300):
            if ui.future is None and not ui.session.busy():
                break
            time.sleep(0.01)
        bot = json.loads(ui._bot_html().split("'bd-botjs'>")[1].split("</script>")[0])
        assert bot["cmd"] == "往前走 1 公尺" and bot["cmdN"] >= 1 and bot["lv"]
    finally:
        ui.quit()


def test_say_shows_before_the_robot_moves_and_is_not_repeated(progress):
    """v10 先講話再動：串流的 say 先進對話框（不再是「想一下」），動作到了以後不會再講一次（語音才不會唸兩次）。"""
    pytest.importorskip("ipywidgets")
    from concurrent.futures import Future

    from bendan.ui.widget_mode import WidgetGame
    ui = WidgetGame(1, "serious", tick=0.01, feedback_rounds=0, progress=progress, seed=0)
    try:
        pending, info = Future(), {"command": "往前走 50 公分", "kind": "command", "depth": 0, "t0": time.perf_counter()}
        ui.future_info, ui.future = info, pending
        ui._render(force=True)
        assert "想一下" in ui.bubble.value
        n = ui.say_n
        ui._early_say(info, "出發囉！")
        ui._render(force=True)
        assert "出發囉！" in ui.bubble.value and "想一下" not in ui.bubble.value and ui.say_n == n + 1
        pos = ui.session.game.pos
        assert ui._listening() and ui.session.game.pos == pos          # 動作還沒到：笨笨先不動
        pending.set_result({"actions": [{"op": "forward", "n": 1}], "say": "出發囉！", "ok": True, "format_ok": True,
                            "raws": [], "latency": 0.5})
        for _ in range(200):
            if ui.future is None and not ui.session.busy():
                break
            time.sleep(0.01)
        assert ui.session.game.pos != pos and ui.say_n == n + 1 and ui.say == "出發囉！"
        info2 = {"discard": True}
        ui._early_say(info2, "不要講")                                   # 被「停」取消的那句不講
        assert ui.say == "出發囉！"
    finally:
        ui.quit()


def test_dialog_waiting_text_changes_with_time(session_factory):
    from bendan.render import dialog_html
    s = session_factory(1)
    assert "想一下" in dialog_html(s, "", True) and "還在想" in dialog_html(s, "", True, waited=4)
    assert "按「停」" in dialog_html(s, "", True, waited=9) and "好" in dialog_html(s, "好", False, waited=9)


def test_graphics_default_auto_with_manual_choices():
    """v10 畫質：預設「自動」（卡了降一級），⚙️ 設定還是可以手選低／中／高。"""
    from bendan.ui.widget_mode import QUALITY_HTML, SCENE3D_JS
    assert all(f"data-q='{k}'" in QUALITY_HTML for k in ("auto", "low", "mid", "high"))
    assert "return QUALITY[q] ? q : 'auto'" in SCENE3D_JS and "function autoTune" in SCENE3D_JS
    assert "QCYCLE = ['auto', 'low', 'mid', 'high']" in SCENE3D_JS
    assert ".bd-static" in SCENE3D_JS and "dyn.skey !== staticSt.skey" in SCENE3D_JS     # 地圖另外送、對得上才用
    assert "owner_faint" not in SCENE3D_JS and "步數用完了" in SCENE3D_JS
