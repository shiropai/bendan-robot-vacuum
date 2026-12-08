"""主畫面封面「X1 標準版」：Three.js 3D 封面（title3d.js）＋ Persona 風的斜切選單；退路是原本的 cover.jpg 靜態封面。"""
import html
import json
import re
import shutil
import subprocess

import ipywidgets  # noqa: F401  （requirements.txt 有；主畫面的按鈕要真的建出來才測得到）

from bendan.ui import widget_mode
from bendan.ui.widget_mode import GAME_CSS, SCENE3D_JS, TITLE3D_JS, TITLE3D_PATH, _js_code, _js_loader, cover_html


def _js_function(src, name):
    start = src.index(f"function {name}(")
    depth, i = 0, src.index("{", start)
    for j in range(i, len(src)):
        depth += {"{": 1, "}": -1}.get(src[j], 0)
        if depth == 0:
            return src[start:j + 1]
    raise AssertionError(name)


def _css_rule(selector):
    m = re.search(re.escape(selector) + r"\{([^}]*)\}", GAME_CSS)
    assert m, selector
    return m.group(1)


def test_cover_html_has_3d_stage_title_and_static_fallback():
    h = cover_html()
    assert "<div class='bd-cover-3d'></div>" in h                    # 3D 畫布放這裡
    assert "data:image/jpeg;base64," in h                              # 退路：原本的封面圖一直墊在底下
    assert "bd-cover-sub'>笨笨<" in h and "bd-cover-main'>掃地機<" in h
    assert "用嘴巴指揮掃地機器人" in h and f"bd-version'>{widget_mode.VERSION}<" in h
    # 3D 第一張畫好之前（或退路時）畫布是透明的，看到的就是封面圖
    assert "opacity:0" in _css_rule(".bd-cover-3d")
    assert "opacity:1" in _css_rule(".bd-cover-3d-on .bd-cover-3d")


def test_title3d_is_embedded_after_scene3d():
    code = _js_code()
    assert TITLE3D_JS == TITLE3D_PATH.read_text(encoding="utf-8") and TITLE3D_JS.strip()
    assert TITLE3D_JS in code and SCENE3D_JS in code
    assert code.index(SCENE3D_JS) < code.index(TITLE3D_JS)           # 封面要用 scene3d.js 裡的 makeBot
    assert "/*TITLE3D*/" not in code and "/*SCENE3D*/" not in code
    assert html.escape(json.dumps(code), quote=True) in _js_loader()


def test_js_passes_node_syntax_check(tmp_path):
    node = shutil.which("node")
    assert node, "需要 Node.js 來檢查 JS 語法"
    full = tmp_path / "loader.js"
    full.write_text("(function (el) {\n" + _js_code() + "\n});\n", encoding="utf-8")   # 跟 new Function('el', code) 一樣的包法
    for path in (full, TITLE3D_PATH):
        r = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr


def test_cover_uses_the_same_robot_model_as_the_game():
    assert SCENE3D_JS.count("function makeBot(THREE, K, shadows)") == 1
    assert SCENE3D_JS.count("function bot3dKit(THREE)") == 1
    assert "makeBot(THREE, KIT, renderer.shadowMap.enabled)" in _js_function(SCENE3D_JS, "make3d")
    assert "makeBot(THREE, K, " in TITLE3D_JS and "bot3dKit(THREE)" in TITLE3D_JS
    code = _js_code()
    for unique in ("var shellProfile", "new THREE.LatheGeometry(shellProfile", "function drawFace(", "function mergeParts("):
        assert code.count(unique) == 1, unique                       # 模型程式只有一份


def test_cover_fallbacks_use_events_not_timers():
    js = TITLE3D_JS
    for timer in ("setTimeout", "setInterval"):
        assert timer not in js, timer
    blocked = _js_function(js, "coverBlocked")
    assert "reducedMotion(win)" in blocked
    assert "matchMedia('(prefers-reduced-motion: reduce)').matches" in _js_function(js, "reducedMotion")
    assert "WebGL2RenderingContext" in blocked and "WebGLRenderingContext" in blocked
    start = _js_function(js, "startCover")
    assert "coverStatic(why)" in start
    assert "loadCoverLibs().then(" in start and "coverStatic('three.js 載不到" in start
    assert "if (gen !== coverGen) return;" in start                  # 載好之前已經離開主畫面：不要再建
    make = _js_function(js, "makeCover")
    assert "catch (err) { coverStatic(" in make                       # 建不起 WebGL 畫布 → 退回靜態封面
    assert "cover.classList.add('bd-cover-3d-on')" in make            # 第一張畫好才把畫布淡入
    assert "new MutationObserver(syncCover)" in js


def test_cover_bloom_follows_quality_and_speed():
    make = _js_function(TITLE3D_JS, "makeCover")
    assert "UnrealBloomPass" in make
    assert "look.bloom" in make and "savedQuality()" in _js_function(TITLE3D_JS, "syncCover")
    assert "function dropBloom(" in make and "slowFrames" in make     # 太慢就關掉泛光
    assert "/examples/jsm/postprocessing/UnrealBloomPass.js/+esm" in TITLE3D_JS


def test_mouse_parallax_is_mouse_only_smoothed_and_capped():
    make = _js_function(TITLE3D_JS, "makeCover")
    assert "e.pointerType !== 'mouse'" in make                        # 觸控不跟（只跑慢動畫）
    assert "Math.max(-1, Math.min(1," in make                         # 上限
    assert "1 - Math.exp(-" in make                                   # lerp 平滑（跟幀率無關）
    assert "robot.rotation.y" in make and "camera.position" in make


def test_leaving_title_stops_and_releases_renderer():
    js = TITLE3D_JS
    sync = _js_function(js, "syncCover")
    assert "bd-cover-live" in _js_function(js, "coverOnTitle")
    assert "stopCover()" in sync and "startCover()" in sync
    assert "visibilityState === 'hidden'" in sync and "setPaused(" in sync
    stop = _js_function(js, "stopCover")
    assert "coverGen++" in stop and "cover3d.dispose()" in stop
    dispose = _js_function(js, "dispose")
    for call in ("cancelAnimationFrame", "renderer.dispose()", "renderer.forceContextLoss()", "removeEventListener('pointermove'"):
        assert call in dispose, call
    assert "addEventListener('visibilitychange', syncCover)" in js


def test_title_screen_buttons_keep_objects_aliases_and_live_class(progress):
    ui = widget_mode.WidgetGame(0, "serious", tick=0.01, progress=progress, seed=0)
    try:
        assert ui.btn_start is ui.btn_play and ui.btn_bench is ui.btn_test
        assert [b.description for b in (ui.btn_play, ui.btn_test, ui.btn_settings, ui.btn_quit)] == \
            ["🎮 遊戲", "🧪 測試", "⚙️ 設定", "結束"]
        for b in (ui.btn_play, ui.btn_test, ui.btn_settings, ui.btn_quit):
            assert "bd-pill" in b._dom_classes
        assert "bd-pill-main" in ui.btn_play._dom_classes
        assert "bd-cover-live" in ui.cover._dom_classes                # 主畫面：封面 3D 會畫
        ui._on_start(None)
        assert not ui.on_title and "bd-cover-live" not in ui.cover._dom_classes   # 進遊戲：前端停掉封面
        ui.act_in.value = json.dumps({"a": "back", "id": 1})
        assert ui.on_title and "bd-cover-live" in ui.cover._dom_classes
    finally:
        ui.quit()
    assert "bd-cover-live" not in ui.cover._dom_classes                # 結束遊戲也停


def test_persona_menu_css():
    pill = _css_rule(".bd-pill")
    assert "skewX(" in pill and "#0b0b0b" in pill and "font-weight:900" in pill
    assert "animation:bdSlamIn" in pill
    hover = _css_rule(".bd-pill:hover,.bd-pill.mod-active")             # 滑過、或開著設定／測試面板
    assert "scale(" in hover and "rotate(" in hover and "#fff" in hover
    active = _css_rule(".bd-pill:active")
    assert active.startswith("animation:bdSlamIn") and "bdImpact .22s" in active    # 進場動畫留在原位，按下才不會重播
    for n in (2, 3, 4):
        assert f".bd-menucol>.bd-pill:nth-child({n}){{animation-delay:" in GAME_CSS   # 依序甩進來
    assert "@media (prefers-reduced-motion: reduce)" in GAME_CSS


def test_frame_releases_cover_when_removed_from_page():
    js = TITLE3D_JS
    frame = _js_function(_js_function(js, "makeCover"), "frame")
    body = frame[frame.index("{") + 1:].lstrip()
    assert body.startswith("// ") or body.startswith("if (!host.isConnected")
    guard = frame[frame.index("if (!host.isConnected && !(dive && cvs.isConnected))"):]
    assert guard.index("stopCover()") < guard.index("requestAnimationFrame")   # 不在頁面上就不再排下一張
    unwatch = _js_function(js, "unwatchCover")
    assert "coverObserver.disconnect()" in unwatch
    assert "removeEventListener('visibilitychange', syncCover)" in unwatch
    assert "var coverObserver = new MutationObserver(syncCover);" in js and "coverObserver.observe(root," in js
    start = _js_function(js, "startCover")
    assert "if (!host.isConnected)" in start                           # 載好時已經被移出頁面：不建場景


def test_frame_guard_runs_in_node_and_stops_without_next_frame(tmp_path):
    node = shutil.which("node")
    assert node, "需要 Node.js"
    frame = _js_function(_js_function(TITLE3D_JS, "makeCover"), "frame")
    unwatch = _js_function(TITLE3D_JS, "unwatchCover")
    script = tmp_path / "frame.js"
    script.write_text(f"""
var log = [];
function stopCover() {{ log.push('stop'); }}
var coverObserver = {{ disconnect: function () {{ log.push('disconnect'); }} }};
function syncCover() {{}}
var coverDoc = {{ removeEventListener: function (t, f) {{ log.push('off:' + t + ':' + (f === syncCover)); }} }};
var win = {{ requestAnimationFrame: function () {{ log.push('raf'); return 1; }}, performance: {{ now: function () {{ return 0; }} }} }};
function pace() {{ log.push('pace'); return false; }}             // 這張不畫：只看會不會排下一張
var host = {{ isConnected: false, ownerDocument: {{ defaultView: win }} }};
var root = {{ isConnected: true }};
var raf = 0, rafWin = null, dive = {{ t0: null }}, cvs = {{ isConnected: true }};
{unwatch}
{frame}
frame();
var diving = log.join(',');
log = []; dive = null; frame();
var a = log.join(',');
log = []; root.isConnected = false; frame();
var all = log.join(',');
log = []; dive = {{ t0: null }}; cvs.isConnected = false; frame();
console.log(JSON.stringify([diving, a, all, log.join(','), coverDoc]));
""", encoding="utf-8")
    r = subprocess.run([node, str(script)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    diving, only_host, all_gone, dive_detached, doc_after = json.loads(r.stdout)
    assert diving == "raf,pace"                                         # 轉場俯衝中（畫布在覆蓋層、還在頁面上）：繼續畫
    assert dive_detached.startswith("stop")                             # 連覆蓋層都被移出頁面：照樣釋放
    assert only_host == "stop"                                          # 只有封面不見：釋放 WebGL，不再排 rAF
    assert all_gone == "stop,disconnect,off:visibilitychange:true"      # 遊戲本體也不在了：監聽一起解除
    assert doc_after is None


def test_quit_then_home_or_back_keeps_cover_static(progress):
    ui = widget_mode.WidgetGame(0, "serious", tick=0.01, progress=progress, seed=0)
    ui._on_start(None)
    ui.quit()
    for i, act in enumerate(("back", "home"), 1):
        ui.act_in.value = json.dumps({"a": act, "id": i})
        assert ui.cover in ui.title_screen.children
        for w in (ui.title_screen, *ui.title_screen.children):     # 主畫面裡沒有任何東西帶 bd-cover-live
            assert "bd-cover-live" not in w._dom_classes, act


# ---- 執行期測試：在 Node 裡真的跑 title3d.js（syncCover → startCover → makeCover → frame），THREE 和瀏覽器換成假的 ----
# 回歸：X1 封面在預設畫質就開泛光、像素比 1.5、每個 rAF 都畫，課程筆電上主執行緒被封面吃滿，選單按鈕要一兩秒才有反應
# （headless Chrome＋swiftshader 量到按 ⚙️ 設定到面板打開 1.6～2.1 秒，舊版主畫面 6～11 毫秒）。

COVER_HARNESS = r"""
var SCENARIO = JSON.parse(process.argv[2]);
var out = { renderers: 0, composers: 0, renders: 0, pixelRatios: [], disposed: 0, statics: [] };
function stub(over) {                       // 什麼屬性都有、怎麼叫都可以的假物件（three.js 場景物件用）
  over = over || {};
  return new Proxy(function () {}, {
    get: function (t, k) {
      if (k in over) return over[k];
      if (k === Symbol.toPrimitive) return function () { return 0; };
      if (k === 'then') return undefined;
      return stub();
    },
    set: function () { return true; },
    apply: function () { return stub(); },
    construct: function () { return stub(); }
  });
}
var NOW = 0, pending = null;
var canvas = { addEventListener: function () {}, removeEventListener: function () {}, remove: function () {} };
var THREE = new Proxy({}, { get: function (t, k) {
  if (k === 'WebGLRenderer') return function () {
    out.renderers++;
    return stub({ domElement: canvas, capabilities: { isWebGL2: true, maxSamples: 4 }, extensions: { has: function () { return true; } },
                  render: function () { out.renders++; }, setPixelRatio: function (p) { out.pixelRatios.push(p); },
                  forceContextLoss: function () { out.disposed++; } });
  };
  if (k === 'Clock') return function () {
    var last = NOW;
    this.getDelta = function () { var d = (NOW - last) / 1000; last = NOW; return d; };
  };
  return stub();
} });
var FX = { EffectComposer: function () { out.composers++; return stub({ render: function () { out.renders++; } }); },
           RenderPass: stub(), UnrealBloomPass: stub(), OutputPass: stub() };
var win = { devicePixelRatio: 2, performance: { now: function () { return NOW; } },
            requestAnimationFrame: function (f) { pending = f; return 1; }, cancelAnimationFrame: function () { pending = null; },
            matchMedia: function () { return { matches: false }; }, WebGL2RenderingContext: function () {} };
var doc = { defaultView: win, visibilityState: 'visible', addEventListener: function () {}, removeEventListener: function () {},
            createElement: function () { return {}; } };
var live = false;
var box = { classList: { contains: function (c) { return c === 'bd-cover-live' && live; } } };
var stage = { addEventListener: function () {}, removeEventListener: function () {} };
var host = { isConnected: true, clientWidth: 1280, clientHeight: 720, ownerDocument: doc, appendChild: function () {} };
var cover = { closest: function () { return stage; }, classList: { add: function () {}, remove: function () {} },
              querySelector: function () { return null; } };
var root = { isConnected: true, ownerDocument: doc, classList: { contains: function (c) { return c === 'bendan-popped'; } },
             addEventListener: function () {}, querySelector: function () { return null; } };
function q(sel) { return { '.bd-coverbox': box, '.bd-cover-3d': host, '.bd-cover': cover }[sel]; }
var QUALITY_NOW = SCENARIO.quality;
function savedQuality() { return QUALITY_NOW; }
var FS_MAX_BUFFER_W = 1920, THREE_BASE = 'unused';
function bot3dKit() { return stub(); }
function makeBot() { return stub(); }
function MutationObserver() { this.observe = function () {}; this.disconnect = function () {}; }
console.info = function (m) { out.statics.push(m); };
(async function () {
/*TITLE3D*/
coverLibs = Promise.resolve({ THREE: THREE, fx: FX });
function runFrames(step, n) { for (var i = 0; i < n && pending; i++) { NOW += step; var f = pending; pending = null; f(NOW); } }
live = true; syncCover();
await coverLibs; await null;
runFrames(SCENARIO.step, SCENARIO.frames);
out.rendersInRun = out.renders;
if (SCENARIO.then) {                        // 主畫面開著時在設定面板換畫質（面板按鈕的 class 變了 → syncCover）
  QUALITY_NOW = SCENARIO.then; syncCover(); await coverLibs; await null;
  runFrames(SCENARIO.step, SCENARIO.frames);
}
syncCover(); await null;                    // 已經退回靜態封面：再被叫到也不重建
out.rafPending = !!pending;
console.log(JSON.stringify(out));
})();
"""


def _run_cover(tmp_path, **scenario):
    node = shutil.which("node")
    assert node, "需要 Node.js"
    script = tmp_path / "cover_run.js"
    script.write_text(COVER_HARNESS.replace("/*TITLE3D*/", TITLE3D_JS), encoding="utf-8")
    r = subprocess.run([node, str(script), json.dumps(scenario)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_cover_default_quality_is_light_capped_at_30fps_and_pixel_ratio_1(tmp_path):
    out = _run_cover(tmp_path, quality="auto", step=1000 / 60, frames=120)     # 60 Hz 螢幕跑 2 秒
    assert out["renderers"] == 1 and out["composers"] == 0                      # 預設（自動＝中）不開泛光
    assert 58 <= out["renders"] <= 61                                           # 每秒最多 30 張，不是 60 張
    assert out["pixelRatios"] and max(out["pixelRatios"]) <= 1                  # 高解析度螢幕（devicePixelRatio 2）也只畫 1 倍
    assert out["statics"] == [] and out["rafPending"]                           # 夠快：3D 封面繼續跑


def test_cover_fps_cap_holds_on_fast_and_slow_monitors(tmp_path):
    fast = _run_cover(tmp_path, quality="mid", step=1000 / 144, frames=288)     # 144 Hz 跑 2 秒
    assert 50 <= fast["renders"] <= 61
    exact = _run_cover(tmp_path, quality="mid", step=1000 / 30, frames=60)      # 30 Hz：每一張都畫
    assert exact["renders"] == 61                                               # 開始時立刻畫的 1 張＋每個 rAF 1 張


def test_cover_bloom_only_on_high_quality(tmp_path):
    high = _run_cover(tmp_path, quality="high", step=1000 / 60, frames=60)
    assert high["composers"] == 1 and max(high["pixelRatios"]) <= 1
    for q in ("auto", "mid"):
        assert _run_cover(tmp_path, quality=q, step=1000 / 60, frames=60)["composers"] == 0, q


def test_low_quality_uses_static_cover_without_building_3d(tmp_path):
    out = _run_cover(tmp_path, quality="low", step=1000 / 60, frames=60)
    assert out["renderers"] == 0 and out["renders"] == 0 and not out["rafPending"]
    assert out["statics"] == ["主畫面改用靜態封面圖：畫質設定為「低」"]


def test_auto_quality_falls_back_to_static_cover_when_too_slow(tmp_path):
    out = _run_cover(tmp_path, quality="auto", step=200, frames=60)            # 每秒 5 張：課程筆電＋軟體算繪的情況
    assert out["disposed"] == 1 and not out["rafPending"]                        # 停掉 rAF、釋放 WebGL
    assert out["rendersInRun"] == 25 and out["renderers"] == 1                   # 量 25 張就放棄，之後不再重建
    assert out["statics"] == ["主畫面改用靜態封面圖：畫面太慢（每秒不到 24 張）"]
    manual = _run_cover(tmp_path, quality="mid", step=200, frames=60)           # 手動選「中」：照使用者的選擇繼續畫
    assert manual["disposed"] == 0 and manual["rafPending"] and manual["statics"] == []


def test_changing_quality_on_title_rebuilds_cover(tmp_path):
    out = _run_cover(tmp_path, quality="mid", then="low", step=1000 / 60, frames=30)
    assert out["disposed"] == 1 and out["renderers"] == 1 and not out["rafPending"]
    assert out["statics"] == ["主畫面改用靜態封面圖：畫質設定為「低」"]
    up = _run_cover(tmp_path, quality="low", then="high", step=1000 / 60, frames=30)
    assert up["renderers"] == 1 and up["composers"] == 1 and up["rafPending"]


# ---- X3 豪華版：角色插入（cut-in）和按「🎮 遊戲」的轉場 ----

def test_cutin_html_has_one_line_per_menu_button_with_face():
    h = widget_mode.cutin_html()
    assert h in cover_html()
    assert [who for who, _, _ in widget_mode.CUTIN] == ["play", "test", "settings", "quit"]
    for who, face, text in widget_mode.CUTIN:
        assert f"data-who='{who}' data-face='{face}'><span>{html.escape(text)}</span>" in h
    for face in {f for _, f, _ in widget_mode.CUTIN}:
        assert f"{face}:" in _js_function(SCENE3D_JS, "drawFace")         # 3D 模型的臉有這個表情
        assert f".bd-cutin[data-face={face}] .bd-cutin-bot i" in GAME_CSS     # 沒有 3D 時 CSS 笨笨也有
    assert "出發！今天也要把地板掃乾淨……大概。" in h and "考試？我、我有準備喔！" in h
    assert "<div class='bd-cutin-shot'><div class='bd-cutin-bot'>" in h


def test_cutin_and_transition_css_and_reduced_motion():
    assert "transform:translateX(115%)" in _css_rule(".bd-cutin") and "visibility:hidden" in _css_rule(".bd-cutin")
    assert "background:transparent" in _css_rule(".bd-cutin-3d.on .bd-cutin-shot")   # 有 3D：窗是透明的，特寫畫在畫布上
    assert "display:none" in _css_rule(".bd-cutin-3d .bd-cutin-bot")
    assert "animation:bdGoOut 1.2s" in _css_rule(".bd-go") and "pointer-events:none" in _css_rule(".bd-go")
    rm = GAME_CSS[GAME_CSS.index("@media (prefers-reduced-motion: reduce)"):]
    assert re.search(r"\{\s*[^{}]*\.bd-cutin-line\.on\{animation:none!important\}", rm)      # 台詞不甩進來
    assert ".bd-cutin,.bd-cutin.on{transform:none;opacity:0;transition:opacity" in rm   # 不甩進來，只淡入淡出
    assert ".bd-cover-3d canvas,.bd-go-cam canvas{" in GAME_CSS


def test_play_starts_game_immediately_regardless_of_transition(progress):
    import inspect
    ui = widget_mode.WidgetGame(0, "serious", tick=0.01, progress=progress, seed=0)
    try:
        for b, who in zip((ui.btn_play, ui.btn_test, ui.btn_settings, ui.btn_quit), ("play", "test", "settings", "quit")):
            assert f"bd-cut-{who}" in b._dom_classes
        assert ui.on_title
        ui.btn_play.click()                                            # 跟前端按下去一樣：同一個呼叫裡就切到遊戲畫面
        assert not ui.on_title and ui.game_screen.layout.display == "flex" and ui.title_screen.layout.display == "none"
        assert "bd-cover-live" not in ui.cover._dom_classes
    finally:
        ui.quit()
    src = inspect.getsource(widget_mode.WidgetGame._on_start) + inspect.getsource(widget_mode.WidgetGame._show_title)
    for delay in ("sleep", "Timer", "after(", "bd-go"):
        assert delay not in src, delay                                 # 轉場純粹是前端畫面效果，Python 不等它


def test_transition_ends_on_animation_events_not_timers():
    js = TITLE3D_JS
    for timer in ("setTimeout", "setInterval", "requestIdleCallback"):
        assert timer not in js, timer
    start = _js_function(js, "coverGoStart")
    assert "addEventListener('animationend', coverGoEnd)" in start and "addEventListener('animationcancel', coverGoEnd)" in start
    assert "reducedMotion(win)" in start
    assert "if (e.target !== coverGo) return;" in _js_function(js, "coverGoEnd")
    assert "addEventListener('click'" in js and "addEventListener('pointerdown'" not in js   # 按下去不疊東西：放開才會是 click
    assert "reducedMotion(win)" in _js_function(js, "coverBlocked")


# 執行期：假 DOM（class、事件冒泡、querySelector 的簡單選擇器）＋假 THREE，真的跑 title3d.js 的 cut-in 和轉場
DOM_HARNESS = r"""
var SC = JSON.parse(process.argv[2]);
var out = { renderers: 0, renders: 0, scissorRenders: 0, targetRenders: 0, faces: [], disposed: 0, statics: [], steps: [] };
function El(tag, cls, attrs) {
  this.tagName = tag; this.className = cls || ''; this.attrs = attrs || {}; this.children = []; this.parentNode = null;
  this.listeners = {}; this.rect = { left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0 }; this.offsetWidth = 200; this.offsetHeight = 40;
  var self = this, props = {};
  this.style = { setProperty: function (k, v) { props[k] = v; }, props: props };
  this.classList = {
    contains: function (c) { return (' ' + self.className + ' ').indexOf(' ' + c + ' ') >= 0; },
    add: function () { for (var i = 0; i < arguments.length; i++) if (!self.classList.contains(arguments[i])) self.className = (self.className + ' ' + arguments[i]).trim(); },
    remove: function (c) { self.className = self.className.split(/\s+/).filter(function (x) { return x && x !== c; }).join(' '); },
    toggle: function (c, on) { if (on === undefined) on = !self.classList.contains(c); if (on) self.classList.add(c); else self.classList.remove(c); return on; }
  };
}
El.prototype.appendChild = function (c) { if (c.parentNode) c.remove(); c.parentNode = this; this.children.push(c); return c; };
El.prototype.remove = function () { var p = this.parentNode; if (p) { p.children.splice(p.children.indexOf(this), 1); this.parentNode = null; } };
El.prototype.getAttribute = function (k) { return k in this.attrs ? this.attrs[k] : null; };
El.prototype.setAttribute = function (k, v) { this.attrs[k] = String(v); };
El.prototype.removeAttribute = function (k) { delete this.attrs[k]; };
El.prototype.addEventListener = function (t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); };
El.prototype.removeEventListener = function (t, f) { var l = this.listeners[t] || []; if (l.indexOf(f) >= 0) l.splice(l.indexOf(f), 1); };
El.prototype.getBoundingClientRect = function () { return this.rect; };
var NO_ANIMS = !!SC.noAnims;                // 動畫根本沒開始（祖先 display:none、使用者關掉動畫）：getAnimations() 是空的、也不會有事件
El.prototype.getAnimations = function () {  // 只有覆蓋層自己有 CSS 動畫；finished 由測試手動 resolve／reject
  if (NO_ANIMS || !this.classList.contains('bd-go')) return [];
  if (!this.anims) { var a = {}; a.finished = new Promise(function (ok, no) { a.resolve = ok; a.reject = no; }); this.anims = [a]; }
  return this.anims;
};
El.prototype.matches = function (sel) {
  if (sel === ':focus-visible') return !!this.focusVisible;
  var m = sel.match(/^((?:\.[\w-]+)*)(?:\[([\w-]+)\])?$/); if (!m) throw new Error('selector ' + sel);
  var self = this;
  return m[1].split('.').filter(Boolean).every(function (c) { return self.classList.contains(c); }) && (!m[2] || m[2] in self.attrs);
};
El.prototype.closest = function (sel) { for (var e = this; e; e = e.parentNode) if (e.matches && e.matches(sel)) return e; return null; };
Object.defineProperty(El.prototype, 'isConnected', { get: function () { for (var e = this; e; e = e.parentNode) if (e === DOC_ROOT) return true; return false; } });
El.prototype.querySelectorAll = function (sel) {
  var parts = sel.trim().split(/\s+/), res = [];
  (function walk(e) { e.children.forEach(function (c) {
    if (c.matches(parts[parts.length - 1])) {
      var ok = true, a = c.parentNode;
      for (var i = parts.length - 2; i >= 0 && ok; i--) { while (a && a !== this && !a.matches(parts[i])) a = a.parentNode; if (!a) ok = false; else a = a.parentNode; }
      if (ok) res.push(c);
    }
    walk(c); }); })(this);
  return res;
};
El.prototype.querySelector = function (sel) { return this.querySelectorAll(sel)[0] || null; };
El.prototype.cloneNode = function () {
  var c = new El(this.tagName, this.className, JSON.parse(JSON.stringify(this.attrs)));
  c.offsetWidth = this.offsetWidth; c.offsetHeight = this.offsetHeight; return c;
};
El.prototype.dispatch = function (type, extra) {
  var ev = Object.assign({ type: type, target: this }, extra || {});
  for (var e = this; e; e = e.parentNode) (e.listeners[type] || []).slice().forEach(function (f) { f.call(e, ev); });
  return ev;
};
var NOW = 0, pending = null;
var win = { devicePixelRatio: 1, performance: { now: function () { return NOW; } },
            requestAnimationFrame: function (f) { pending = f; return 1; }, cancelAnimationFrame: function () { pending = null; },
            matchMedia: function (m) { return { matches: SC.reduced && m.indexOf('reduced-motion') >= 0 }; }, WebGL2RenderingContext: function () {} };
var doc = { defaultView: win, visibilityState: 'visible', addEventListener: function () {}, removeEventListener: function () {},
            createElement: function (t) { var e = new El(t); e.ownerDocument = doc; return e; } };
El.prototype.ownerDocument = doc;
var DOC_ROOT = new El('body');
// 舞台：主畫面（封面＋cut-in 面板＋選單）
var root = DOC_ROOT.appendChild(new El('div', 'bendan-game bendan-popped'));
var stage = root.appendChild(new El('div', 'bendan-stage')); stage.rect = { left: 0, top: 0, right: 1280, bottom: 720, width: 1280, height: 720 };
var title = stage.appendChild(new El('div', 'bd-titlescreen'));
var box = title.appendChild(new El('div', 'bd-coverbox'));
var cover = box.appendChild(new El('div', 'bd-cover'));
var host = cover.appendChild(new El('div', 'bd-cover-3d')); host.clientWidth = 1280; host.clientHeight = 720;
var cut = cover.appendChild(new El('div', 'bd-cutin'));
var shot = cut.appendChild(new El('div', 'bd-cutin-shot')); shot.rect = { left: 900, top: 80, right: 1240, bottom: 420, width: 340, height: 340 };
SC.lines.forEach(function (l) { cut.appendChild(new El('div', 'bd-cutin-line', { 'data-who': l[0], 'data-face': l[1] })); });
var menu = title.appendChild(new El('div', 'bd-menucol'));
var pills = {};
['play', 'test', 'settings', 'quit'].forEach(function (k, i) {
  var b = menu.appendChild(new El('button', 'jupyter-button bd-pill bd-cut-' + k));
  b.rect = { left: 60, top: 340 + i * 60, right: 300, bottom: 380 + i * 60, width: 240, height: 40 };
  pills[k] = b.appendChild(new El('i', 'fa'));             // 點到按鈕裡面的圖示，事件也要認得是哪顆
  pills[k].button = b;
});
var THREE = new Proxy({}, { get: function (t, k) {
  if (k === 'WebGLRenderer') return function () {
    out.renderers++; var scissor = false, target = null;
    var cvs = doc.createElement('canvas'); cvs.rect = { left: 0, top: 0, right: 1280, bottom: 720, width: 1280, height: 720 };
    return stub({ domElement: cvs, capabilities: { isWebGL2: true, maxSamples: 4 }, extensions: { has: function () { return true; } },
                  setScissorTest: function (on) { scissor = on; }, setRenderTarget: function (t) { target = t; },
                  render: function () { out.renders++; if (scissor) out.scissorRenders++; if (target) out.targetRenders++; },
                  forceContextLoss: function () { out.disposed++; } });
  };
  if (k === 'Clock') return function () { var last = NOW; this.getDelta = function () { var d = (NOW - last) / 1000; last = NOW; return d; }; };
  return stub();
} });
function stub(over) {
  over = over || {};
  return new Proxy(function () {}, {
    get: function (t, k) {
      if (k in over) return over[k];
      if (k === Symbol.toPrimitive) return function () { return 0; };
      if (k === 'then') return undefined;
      return stub();
    },
    set: function () { return true; }, apply: function () { return stub(); }, construct: function () { return stub(); }
  });
}
function q(sel) { return root.querySelector(sel); }
function savedQuality() { return SC.quality; }
var FS_MAX_BUFFER_W = 1920, THREE_BASE = 'unused';
function bot3dKit() { return stub(); }
function makeBot() { return stub({ drawFace: function (f) { out.faces.push(f); } }); }
function MutationObserver() { this.observe = function () {}; this.disconnect = function () {}; }
console.info = function (m) { out.statics.push(m); };
function runFrames(n) { for (var i = 0; i < n && pending; i++) { NOW += 1000 / 30; var f = pending; pending = null; f(NOW); } }
function canvasIn(sel) { var e = root.querySelector(sel); return !!e && e.children.some(function (c) { return c.tagName === 'canvas'; }); }
function state(tag) {
  var on = cut.querySelectorAll('.bd-cutin-line').filter(function (l) { return l.classList.contains('on'); }).map(function (l) { return l.getAttribute('data-who'); });
  out.steps.push({ tag: tag, cutOn: cut.classList.contains('on'), lines: on, face: cut.getAttribute('data-face'), cut3d: cut.classList.contains('bd-cutin-3d'),
                   go: root.querySelectorAll('.bd-go').length, shards: root.querySelectorAll('.bd-go .bd-go-shard').length,
                   canvasInCover: canvasIn('.bd-cover-3d'), canvasInGo: canvasIn('.bd-go-cam'), renderers: out.renderers, disposed: out.disposed,
                   scissorRenders: out.scissorRenders, targetRenders: out.targetRenders, lastFace: out.faces[out.faces.length - 1], rafPending: !!pending,
                   faces: out.faces.length });
}
(async function () {
/*TITLE3D*/
coverLibs = Promise.resolve({ THREE: THREE, fx: null });
box.classList.add('bd-cover-live'); syncCover(); await coverLibs; await null;   // Python 顯示主畫面
runFrames(10); state('ready');
pills.test.dispatch('pointerover'); runFrames(3); state('hover-test');
pills.quit.dispatch('pointerover'); runFrames(3); state('hover-quit');
menu.dispatch('pointerover'); runFrames(3); state('hover-gap');
pills.settings.button.focusVisible = true; pills.settings.button.dispatch('focusin'); runFrames(2); state('focus-settings');
pills.settings.button.dispatch('focusout', { relatedTarget: null }); state('blur');
pills.test.button.classList.add('mod-active'); pills.test.dispatch('pointerover'); syncCover(); state('panel-open');
pills.test.button.classList.remove('mod-active'); syncCover(); state('panel-closed');
pills.play.dispatch('pointerover');
pills.play.dispatch('click'); runFrames(3); state('clicked');
if (!SC.stayOnTitle) {                      // Python 切到遊戲畫面：拿掉 class 時 ipywidgets 重畫封面那段 HTML（舊的 host 不在頁面上了）
  box.classList.remove('bd-cover-live'); title.style.display = 'none';
  host.remove(); cover.appendChild(new El('div', 'bd-cover-3d')); syncCover();
}
runFrames(10); state('python-switched');
var shard = root.querySelector('.bd-go .bd-go-shard'); if (shard) shard.dispatch('animationend'); state('shard-ended');
var go = root.querySelector('.bd-go'); if (go) go.dispatch('animationend'); runFrames(3); state('go-ended');
pills.play.dispatch('click'); state('clicked-again');
var go2 = root.querySelector('.bd-go'); if (go2) go2.dispatch('animationcancel'); state('cancelled');
function settle() { return new Promise(function (ok) { setImmediate(ok); }); }
function goEl() { return root.querySelector('.bd-go'); }
if (SC.extra === 'idempotent') {            // 事件和 finished 都會來：收尾只做一次，舊覆蓋層遲到的訊號不動到新的
  pills.play.dispatch('click'); var a = goEl(); a.dispatch('animationend'); state('a-ended');
  pills.play.dispatch('click'); var b = goEl(); state('b-started');
  a.dispatch('animationend'); a.anims[0].resolve(); await settle(); state('a-late');
  b.anims[0].resolve(); await settle(); state('b-finished');         // 沒有事件，只靠 finished 也會收尾
  b.dispatch('animationend'); b.dispatch('animationcancel'); await settle(); state('b-late');
  pills.play.dispatch('click'); var c = goEl(); c.anims[0].reject(new Error('AbortError')); await settle(); state('c-aborted');
  out.coverGoNull = coverGo === null;
}
if (SC.extra === 'detach') {                // 覆蓋層沒收到事件就被移出頁面（例如前端整塊重畫）
  pills.play.dispatch('click'); goEl().remove(); state('detached');
  pills.play.dispatch('click'); state('replay');                      // coverGoStart 先清掉舊的，再播一次
  goEl().remove(); syncCover(); out.coverGoNullAfterSync = coverGo === null; state('synced');
  pills.play.dispatch('click'); state('replay2');
  goEl().dispatch('animationend'); state('replay2-ended');
}
console.log(JSON.stringify(out));
})();
"""


def _run_dom(tmp_path, **sc):
    node = shutil.which("node")
    assert node, "需要 Node.js"
    sc.setdefault("lines", [[w, f] for w, f, _ in widget_mode.CUTIN])
    script = tmp_path / "dom_run.js"
    script.write_text(DOM_HARNESS.replace("/*TITLE3D*/", TITLE3D_JS), encoding="utf-8")
    r = subprocess.run([node, str(script), json.dumps(sc)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    return out, {s["tag"]: s for s in out["steps"]}


def test_cutin_switches_line_and_face_per_button_in_3d(tmp_path):
    out, st = _run_dom(tmp_path, quality="mid")
    assert st["ready"]["cut3d"] and not st["ready"]["cutOn"] and st["ready"]["scissorRenders"] == 0
    assert st["hover-test"]["cutOn"] and st["hover-test"]["lines"] == ["test"] and st["hover-test"]["lastFace"] == "scared"
    assert st["hover-test"]["scissorRenders"] >= 3                     # 特寫：同一個 renderer 在窗那一塊再畫一次
    assert st["hover-test"]["targetRenders"] == st["hover-test"]["scissorRenders"]   # 先畫進小貼圖（較低解析度）再貼上去
    assert st["hover-quit"]["lines"] == ["quit"] and st["hover-quit"]["face"] == "sad" and st["hover-quit"]["lastFace"] == "sad"
    gap = st["hover-gap"]
    assert not gap["cutOn"] and gap["lines"] == [] and gap["lastFace"] == "happy"
    assert gap["scissorRenders"] == st["hover-quit"]["scissorRenders"]   # 收起來就不再多畫
    assert st["focus-settings"]["lines"] == ["settings"] and st["focus-settings"]["lastFace"] == "think"   # 鍵盤也會插入
    assert not st["blur"]["cutOn"]
    assert not st["panel-open"]["cutOn"] and st["panel-closed"]["lines"] == ["test"]   # 設定／測試面板開著時不插入
    assert out["renderers"] == 1                                        # 沒有第二個 WebGL


def test_cutin_without_3d_shows_line_and_css_bot(tmp_path):
    out, st = _run_dom(tmp_path, quality="low")
    assert out["renderers"] == 0 and out["statics"] == ["主畫面改用靜態封面圖：畫質設定為「低」"]
    assert st["hover-test"]["cutOn"] and st["hover-test"]["lines"] == ["test"] and st["hover-test"]["face"] == "scared"
    assert not st["hover-test"]["cut3d"]                              # 窗裡是 CSS 畫的笨笨
    assert st["hover-quit"]["face"] == "sad" and not st["hover-gap"]["cutOn"]
    # 轉場照樣播（沒有 3D 鏡頭），一樣等覆蓋層自己的動畫事件收尾
    assert st["clicked"]["go"] == 1 and st["clicked"]["shards"] == 8 and not st["clicked"]["canvasInGo"]
    assert st["shard-ended"]["go"] == 1 and st["go-ended"]["go"] == 0


def test_transition_dives_then_releases_cover_on_animationend(tmp_path):
    out, st = _run_dom(tmp_path, quality="mid")
    c = st["clicked"]
    assert c["go"] == 1 and c["shards"] == 8                          # 四顆按鈕各碎成兩半
    assert c["canvasInGo"] and not c["canvasInCover"] and c["lastFace"] == "cool"   # 畫布搬進覆蓋層俯衝
    sw = st["python-switched"]
    assert sw["go"] == 1 and sw["disposed"] == 0 and sw["rafPending"]  # Python 已經切走，俯衝還在畫，不提早釋放
    assert st["shard-ended"]["go"] == 1 and st["shard-ended"]["disposed"] == 0   # 子元素的動畫結束不算
    end = st["go-ended"]
    assert end["go"] == 0 and end["disposed"] == 1 and not end["rafPending"] and not end["canvasInGo"]
    assert st["clicked-again"]["go"] == 1 and st["cancelled"]["go"] == 0   # 動畫被取消（例如被藏起來）也會收尾
    assert out["renderers"] == 1


def test_transition_returns_to_title_when_game_did_not_start(tmp_path):
    out, st = _run_dom(tmp_path, quality="mid", stayOnTitle=True)      # 例如關卡沒解鎖：Python 留在主畫面
    end = st["go-ended"]
    assert end["go"] == 0 and end["disposed"] == 0 and end["canvasInCover"] and end["rafPending"]
    assert out["renderers"] == 1


def test_reduced_motion_skips_transition_and_3d(tmp_path):
    out, st = _run_dom(tmp_path, quality="mid", reduced=True)
    assert out["renderers"] == 0 and out["statics"] == ["主畫面改用靜態封面圖：系統設定了「減少動態效果」"]
    assert st["clicked"]["go"] == 0                                    # 不播轉場
    assert st["hover-test"]["cutOn"] and st["hover-test"]["lines"] == ["test"]   # 台詞照樣出現（CSS 只淡入淡出）


def test_transition_ends_at_once_when_animation_never_starts(tmp_path):
    out, st = _run_dom(tmp_path, quality="mid", stayOnTitle=True, noAnims=True)   # 祖先 display:none、使用者關掉動畫
    c = st["clicked"]
    assert c["go"] == 0 and c["canvasInCover"] and not c["canvasInGo"] and c["rafPending"]   # 不留一層蓋在畫面上
    assert st["clicked-again"]["go"] == 0 and out["renderers"] == 1


def test_transition_end_is_idempotent_and_also_follows_finished(tmp_path):
    out, st = _run_dom(tmp_path, quality="mid", stayOnTitle=True, extra="idempotent")
    assert st["a-ended"]["go"] == 0 and st["b-started"]["go"] == 1 and st["b-started"]["canvasInGo"]
    late = st["a-late"]
    assert late["go"] == 1 and late["canvasInGo"] and late["faces"] == st["b-started"]["faces"]   # 舊的遲到訊號不動到新的
    fin = st["b-finished"]
    assert fin["go"] == 0 and fin["canvasInCover"] and fin["faces"] == late["faces"] + 1          # 只靠 finished 收尾
    assert st["b-late"]["faces"] == fin["faces"] and st["b-late"]["go"] == 0                     # 事件再來也不重做
    assert st["c-aborted"]["go"] == 0 and st["c-aborted"]["canvasInCover"] and out["coverGoNull"]   # 被取消也收尾
    assert out["renderers"] == 1 and st["c-aborted"]["disposed"] == 0


def test_transition_replays_after_overlay_left_page_without_events(tmp_path):
    out, st = _run_dom(tmp_path, quality="mid", stayOnTitle=True, extra="detach")
    assert st["detached"]["go"] == 0
    r = st["replay"]
    assert r["go"] == 1 and r["shards"] == 8 and r["canvasInGo"]       # 再按一次遊戲照樣播
    assert out["coverGoNullAfterSync"] and st["synced"]["canvasInCover"] and st["synced"]["rafPending"]   # syncCover 也會收尾
    assert st["replay2"]["go"] == 1 and st["replay2-ended"]["go"] == 0 and st["replay2-ended"]["canvasInCover"]
    assert out["renderers"] == 1


def test_cover_fov_is_one_constant():
    js = TITLE3D_JS
    assert "var COVER_FOV = 38;" in js and js.count("COVER_FOV") == 4
    assert not re.search(r"\b38\b", js.replace("var COVER_FOV = 38;", ""))
