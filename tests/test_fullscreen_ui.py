"""⛶ 全螢幕遊戲版面、🙈 隱藏介面、🌙 夜間、錄影畫質、自動降畫質：檢查產生出來的 CSS／JS 內容。"""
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


def test_head_has_fullscreen_hideui_and_night_buttons(progress):
    pytest.importorskip("ipywidgets")
    ui = widget_mode.WidgetGame(1, "serious", tick=0.01, progress=progress, seed=0)
    try:
        head = ui._head_html()
        assert "data-act='fullscreen'" in head
        assert "data-act='hideui'" in head and "🙈 隱藏介面" in head
        assert "data-act='night'" in head and "🌙 夜間" in head
        assert "<kbd>F</kbd> 全螢幕" in ui.keys.value and "<kbd>H</kbd> 隱藏介面" in ui.keys.value
        # 版面要靠這些 class 找到元素
        for w, cls in ((ui.game_screen, "bd-gamescreen"), (ui.board3d, "bd-board3dw"), (ui.board, "bd-boardw"),
                       (ui.extra, "bd-extra")):
            assert cls in w._dom_classes, cls
    finally:
        ui.quit()


def test_fullscreen_layout_css_fills_viewport():
    root = _css_rule(".bendan-game.bd-fs")
    assert "position:fixed" in root and "100vw" in root and "100vh" in root
    host = _css_rule(".bd-fs .bd-3dhost")
    assert "position:fixed" in host and "100vw" in host and "100vh" in host and "z-index:-1" in host
    canvas = _css_rule(".bd-fs .bd-3dhost canvas")
    assert "width:100%!important" in canvas and "height:100%!important" in canvas
    # 介面疊在畫面上：覆蓋層本身不擋滑鼠，按鈕列、輸入框、對話框要能點
    assert "pointer-events:none" in _css_rule(".bd-fs .bd-gamescreen")
    assert re.search(r"\.bd-fs \.bd-topbar,[^{]*\.bd-fs \.bendan-inputrow,[^{]*\.bd-fs \.bd-bubble[^{]*\{pointer-events:auto\}",
                     GAME_CSS)


def test_fullscreen_api_just_toggles_bd_fs_class():
    assert "root.addEventListener('fullscreenchange'" in GAME_JS
    assert "var fs = root.ownerDocument.fullscreenElement === root;" in GAME_JS
    assert "root.classList.toggle('bd-fs', fs);" in GAME_JS
    # 3D 畫布高度：全螢幕版面用 host 的實際高度，平常才是 寬×0.6
    fit = _js_function(SCENE3D_JS, "fitCanvas")
    assert "root.classList.contains('bd-fs')" in fit
    assert "fs ? (host.clientHeight" in fit and "Math.round(W * 0.6)" in fit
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
    assert ".bd-noui .bendan-left>:not(.bd-board3dw)" in GAME_CSS and ".bd-noui .bendan-right" in GAME_CSS
    assert ".bd-noui .bd-gamescreen>:not(.bendan-main)" in GAME_CSS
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


def test_adaptive_quality_constants_and_rules():
    m = re.search(r"var ADAPT_MIN_FPS = (\d+), ADAPT_WINDOWS = (\d+), ADAPT_WINDOW_MS = (\d+), "
                  r"ADAPT_COOLDOWN_MS = (\d+), ADAPT_GRACE_MS = (\d+);", SCENE3D_JS)
    assert m and tuple(map(int, m.groups())) == (40, 3, 1000, 10000, 5000)
    assert SCENE3D_JS.index("var ADAPT_MIN_FPS") < SCENE3D_JS.index("async function make3d")
    adapt = _js_function(SCENE3D_JS, "adaptQuality")
    assert "!REC" in adapt and "!adapt.idle" in adapt and "now - levelAt > ADAPT_GRACE_MS" in adapt
    assert "setQuality(QORDER[qi - 1], true)" in adapt and "qi <= 0" in adapt   # 只降不升、最低就停
    assert "畫面有點卡，自動把畫質降到「" in adapt
    assert "QORDER[qi + 1]" not in SCENE3D_JS


def test_update_only_reuploads_changed_textures_and_compiles_new_scene():
    update = _js_function(SCENE3D_JS, "update")
    # v9：頭上 emoji 換成迷因圖；迷因 id 沒變就不重傳貼圖（setMeme 開頭擋掉），只有 showMeme 會設 needsUpdate
    assert "setMeme(R.meme);" in update and "needsUpdate" not in update.split("setMeme(R.meme);")[0][-200:]
    assert "if (id === memeId) return;" in _js_function(SCENE3D_JS, "setMeme")
    assert SCENE3D_JS.count("memeSpr.material.needsUpdate") == 1
    assert "if (key === faceKey) return;" in _js_function(SCENE3D_JS, "drawFace")   # 同一張臉不重畫
    assert "if (rebuilt) renderer.compile(scene, camera);" in update
    # 換畫質會清掉 staticKey → update 重建靜態場景 → 也會重新 compile
    assert "staticKey = ''; update(lastSt);" in _js_function(SCENE3D_JS, "setQuality")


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
    assert "if (!fs) root.classList.remove('bd-noui');" in handler


def test_shortcut_keys_stop_propagation():
    for k, call in (("f", "fullscreen();"), ("h", "setUIHidden(!isUIHidden(), true);"), ("n", "toggleNight();")):
        assert f"if (k === '{k}') {{ e.preventDefault(); e.stopPropagation(); {call} }}" in GAME_JS


def test_night_off_always_allowed_on_dark_level():
    night = _js_function(SCENE3D_JS, "setNight")
    guard, rest = night.split("night = !!on;")
    assert "on && dark" in guard and "return night;" in guard
    assert "root.classList.toggle('bd-night', night);" in rest
