"""⛶ 全螢幕、🙈 隱藏介面、🌙 夜間、錄影畫質、畫質「自動」：檢查產生出來的 CSS／JS 內容。

v10 合併說明：main 的 bd-fs 滿版 CSS 版面、標題列按鈕、只降不升的 ADAPT_* 自動降畫質都被 v10 的設計取代
（遊戲本來就開在全畫面的獨立視窗、按鈕在右上角 ⚙️ 選單、畫質「自動」會升也會降），對應的測試改成檢查 v10 的做法。
"""
import re

import pytest

from bendan.ui import widget_mode
from bendan.ui.widget_mode import GAME_CSS, GAME_JS, SCENE3D_JS, _js_loader


def _css_rule(selector):
    """找出某個 selector 的 CSS 內容（selector 必須是規則開頭的完整寫法）。"""
    m = re.search(re.escape(selector) + r"\{([^}]*)\}", GAME_CSS)
    assert m, selector
    return m.group(1)


def _js_function(src, name):
    start = src.index(f"function {name}(")
    depth, i = 0, src.index("{", start)
    for j in range(i, len(src)):
        depth += {"{": 1, "}": -1}.get(src[j], 0)
        if depth == 0:
            return src[start:j + 1]
    raise AssertionError(name)


def test_menu_has_fullscreen_hideui_and_night_buttons(progress):
    # v10：這些按鈕在右上角 ⚙️ 選單（menu_html），快捷鍵寫在模組說明裡（沒有 main 的快捷鍵提示列 ui.keys）
    menu = widget_mode.menu_html()
    assert "data-act='fullscreen'" in menu
    assert "data-act='hideui'" in menu and "🙈 隱藏介面" in menu
    assert "data-act='night'" in menu and "🌙 夜間" in menu
    assert "data-act='rec-lock'" in menu and "bd-lockbtn" in menu
    assert "F＝全螢幕" in widget_mode.__doc__ and "H＝隱藏" in widget_mode.__doc__ and "N＝🌙 夜間" in widget_mode.__doc__
    pytest.importorskip("ipywidgets")
    ui = widget_mode.WidgetGame(1, "serious", tick=0.01, progress=progress, seed=0)
    try:
        # 隱藏介面的 CSS 要靠這些 class 找到元素
        for w, cls in ((ui.game_screen, "bd-gamescreen"), (ui.board3d, "bd-3dwrap"), (ui.extra, "bd-extraw")):
            assert cls in w._dom_classes, cls
    finally:
        ui.quit()


def test_3d_fills_game_window_css():
    # v10：3D 畫面本來就佔滿整個遊戲視窗（沒有 main 的 bd-fs 滿版版面）
    assert "bd-fs" not in GAME_CSS
    assert "inset:0" in _css_rule(".bd-3dhost")
    canvas = _css_rule(".bd-3dhost canvas")
    assert "width:100%!important" in canvas and "height:100%!important" in canvas


def test_fit_canvas_uses_host_size_and_buffer_cap():
    assert "root.addEventListener('fullscreenchange'" in GAME_JS
    assert "var fs = root.ownerDocument.fullscreenElement === root;" in GAME_JS
    # 3D 畫布高度（v10）：主機有高度就用主機的實際高度，舊版面沒有高度時才是 寬×0.6；繪圖緩衝區最寬 1920
    fit = _js_function(SCENE3D_JS, "fitCanvas")
    assert "bd-fs" not in fit
    assert "host.clientHeight > 80 ? host.clientHeight : Math.round(W * 0.6)" in fit
    assert "FS_MAX_BUFFER_W / W" in fit and "var FS_MAX_BUFFER_W = 1920" in SCENE3D_JS
    assert "fitCanvas(now)" in _js_function(SCENE3D_JS, "loop")


def test_shortcuts_ignored_while_typing():
    assert "function typing(e)" in GAME_JS
    assert re.search(r"/\^\(INPUT\|TEXTAREA\|SELECT\)\$/", GAME_JS)
    handler = GAME_JS.split("root.addEventListener('keydown'")[1].split("}, true);")[0]
    guard = handler.index("if (typing(e) ||")
    for key in ("'f'", "'h'", "'n'"):
        assert handler.index(f"k === {key}") > guard, key       # 快捷鍵都在「正在打字就不理」之後
    assert "fullscreen()" in handler and "setUIHidden(!isUIHidden(), true)" in handler and "toggleNight()" in handler


def test_hide_ui_hides_everything_but_canvas_and_is_scriptable():
    assert ".bd-noui .bd-3dhost>:not(canvas)" in GAME_CSS
    assert ".bd-noui .bd-gamescreen>:not(.bd-3dwrap)" in GAME_CSS          # v10 版面：只留 3D 那一層
    assert "root.__bendanUI = { hideUI:" in GAME_JS and "isUIHidden: isUIHidden" in GAME_JS
    hide = _js_function(GAME_JS, "setUIHidden")
    assert "bd-noui" in hide and "按 <kbd>H</kbd>" in hide          # 隱藏時提示怎麼叫回來
    assert "toggleNight" in _js_loader()


def test_recording_quality_for_big_canvas():
    assert "var REC_BIG_W = 1600, REC_BIG_FPS = 60, REC_BIG_BPS = 16000000" in SCENE3D_JS
    assert "var REC_W = 1280, REC_H = 768, REC_FPS = 30, REC_BPS = 5000000" in SCENE3D_JS
    start = _js_function(SCENE3D_JS, "startRec")
    assert "c.captureStream(big ? REC_BIG_FPS : REC_FPS)" in start
    assert "big = c.width >= REC_BIG_W" in start and "videoBitsPerSecond: bps" in start
    assert "c.width = fs ? cvs.width : REC_W" in start             # 全螢幕錄影＝畫布的實際大小
    assert "5000000 }" not in start


def test_auto_quality_rules():
    # v10 的畫質「自動」取代 main 只降不升的 ADAPT_*：卡了降一級、一直很順升一級，錄影／閒置／剛換關不量
    assert "ADAPT_MIN_FPS" not in SCENE3D_JS and "function adaptQuality" not in SCENE3D_JS
    assert "QCYCLE = ['auto', 'low', 'mid', 'high']" in SCENE3D_JS
    tune = _js_function(SCENE3D_JS, "autoTune")
    assert "qmode !== 'auto' || REC || throttled || now < autoHold" in tune
    assert "applyTier(QORDER[i - 1])" in tune and "applyTier(QORDER[i + 1])" in tune
    assert "autoHold = levelAt + 3000" in _js_function(SCENE3D_JS, "update")


def test_update_only_reuploads_changed_textures_and_compiles_new_scene():
    update = _js_function(SCENE3D_JS, "update")
    # v9：頭上 emoji 換成迷因圖；迷因 id 沒變就不重傳貼圖（setMeme 開頭擋掉），只有 showMeme 會設 needsUpdate
    assert "setMeme(R.meme);" in update and "needsUpdate" not in update.split("setMeme(R.meme);")[0][-200:]
    assert "if (id === memeId) return;" in _js_function(SCENE3D_JS, "setMeme")
    assert SCENE3D_JS.count("memeSpr.material.needsUpdate") == 1
    assert "if (key === faceKey) return;" in _js_function(SCENE3D_JS, "drawFace")   # 同一張臉不重畫
    assert "if (rebuilt) renderer.compile(scene, camera);" in update
    # 換畫質會清掉 staticKey → update 重建靜態場景 → 也會重新 compile
    assert "staticKey = ''; update(lastSt);" in _js_function(SCENE3D_JS, "applyTier")   # v10：實際換畫質在 applyTier


def test_night_mode_is_visual_only():
    light = _js_function(SCENE3D_JS, "applyLighting")
    assert "var dk = dark || night;" in light and "ceilMat.emissiveIntensity" in light
    night = _js_function(SCENE3D_JS, "setNight")
    assert "if (on && dark)" in night and "bd-night" in night
    assert "if (dark)" not in night                      # 暗關卡只擋「打開」，關掉夜間永遠可以
    assert "night" not in _js_function(SCENE3D_JS, "update").replace("applyLighting", "")


def test_leaving_fullscreen_restores_ui():
    i = GAME_JS.index("root.addEventListener('fullscreenchange'")
    handler = GAME_JS[i:GAME_JS.index("});", i)]
    assert "if (!fs) root.classList.remove('bd-noui', 'bd-noui-silent');" in handler


def test_shortcut_keys_stop_propagation():
    for k, call in (("f", "fullscreen();"), ("h", "setUIHidden(!isUIHidden(), true);"), ("n", "toggleNight();")):
        assert f"if (k === '{k}') {{ e.preventDefault(); e.stopPropagation(); {call} }}" in GAME_JS


def test_night_off_always_allowed_on_dark_level():
    night = _js_function(SCENE3D_JS, "setNight")
    guard, rest = night.split("night = !!on;")
    assert "on && dark" in guard and "return night;" in guard
    assert "root.classList.toggle('bd-night', night);" in rest
