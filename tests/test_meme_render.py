"""迷因反應圖接進 3D 畫面：scene_state 帶 id、素材包帶圖（只送一次）、遊戲視窗會算、JS 只在換圖時更新。"""
import json
from pathlib import Path

import pytest

from bendan.gameplay.memes import MEMES, POOLS
from bendan.gameplay.mood import Tone
from bendan.render.scene import scene_html, scene_state
from bendan.session import NullLogger, Session
from bendan.world.game import Game


def _state(html):
    return json.loads(html.split("class='bd-state'>")[1].split("</script>")[0])


def test_scene_state_meme_defaults_to_none_and_passes_id():
    g = Game(1)
    assert scene_state(g)["robot"]["meme"] is None                     # 舊呼叫方式不變
    assert scene_state(g, meme="dafoe")["robot"]["meme"] == "dafoe"
    assert _state(scene_html(g, meme="pikachu"))["robot"]["meme"] == "pikachu"
    assert "data:image" not in scene_html(g, meme="pikachu")           # 每次重畫只送 id，不送圖


def test_assets_bundle_embeds_all_memes_once():
    from bendan.render.assets3d import asset_bundle_json
    d = json.loads(asset_bundle_json().replace("<\\/", "</"))
    assert set(d["memes"]) == set(MEMES) and len(d["memes"]) == 22
    assert all(v.startswith("data:image/jpeg;base64,/9j/") for v in d["memes"].values())


def test_session_meme_scolded_thinking_normal():
    from bendan.ui.widget_mode import session_meme
    s = Session(level_id=1, mode="silly", logger=NullLogger(), seed=1)
    with s.lock:
        assert session_meme(s) is None                                 # 什麼事都沒有
        assert session_meme(s, thinking=True) in POOLS["thinking"]
        s.last_tone = Tone(tags=["罵人"])                              # v10 沒有 mood：語氣標籤在 session.last_tone
        assert session_meme(s) in POOLS["scolded"]
        s.last_tone = None
        s.game.damage = 2
        assert session_meme(s) in POOLS["damaged"]
    off = Session(level_id=1, mode="silly", logger=NullLogger(), seed=1, gameplay=False)
    off.last_tone = Tone(tags=["罵人"])                                 # 非遊戲模式不看語氣標籤
    assert session_meme(off) is None


def test_widget_render_passes_meme_into_scene():
    pytest.importorskip("ipywidgets")
    from bendan.ui import widget_mode
    ui = widget_mode.WidgetGame(level=1, mode="silly", tick=0.5, seed=1, tts=False)
    try:
        s = ui.session
        with s.lock:
            s.last_tone = Tone(tags=["罵人"])
        ui._render(force=True)
        assert _state(ui.board.value)["robot"]["meme"] in POOLS["scolded"]
        with s.lock:
            s.last_tone = None
            s.emotion = None
        ui._render(force=True)
        assert _state(ui.board.value)["robot"]["meme"] is None
        assert '"memes"' in ui.assets3d.value
    finally:
        ui.quit()


def test_scene3d_js_meme_change_guard_and_pop():
    from bendan.ui.widget_mode import SCENE3D_JS
    js = SCENE3D_JS
    assert "setMeme(R.meme)" in js and "if (id === memeId) return;" in js       # 只有換圖才更新
    assert "addTween(0.25" in js and "memePop" in js                             # 彈出動畫
    assert "toneMapped: false" in js and "img.onload" in js and "assets.memes" in js
    assert "spriteTex(emo)" not in js and "sprite('🚫'" in js                     # emoji 拿掉，禁區標示保留
    assert Path(__file__).resolve().parent.parent.joinpath("bendan", "ui", "scene3d.js").read_text(encoding="utf-8") == js
