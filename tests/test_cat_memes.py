"""3D 迷因演出（貓迷因＋後室＋義大利 brainrot）：觸發判斷、追蹤器（seq 只在新觸發時遞增）、scene_state 欄位、JS 接線。

最後一個測試用 playwright 開一個最小頁面真的跑 3D（需要 chromium 和連得到 cdn.jsdelivr.net 的網路；沒有就跳過）。
"""
import json
from pathlib import Path

import pytest

from bendan.gameplay.memes import (BACKROOMS_TURNS, BANANA_STREAK, CAT_MEMES, CAT_ORDER, MEME_UNLOCKS, SCENE_ACTS,
                                   CatMemeTracker, act_chance, act_rolls, backrooms_due, meme_tier, pick_cat_meme,
                                   scene_extras, unlocked_acts)
from bendan.render.scene import scene_dynamic, scene_html, scene_state, scene_static
from bendan.world.game import E, Game

JS = Path(__file__).resolve().parent.parent.joinpath("bendan", "ui", "scene3d.js").read_text(encoding="utf-8")


def _state(html):
    return json.loads(html.split("class='bd-state'>")[1].split("</script>")[0])


# ---------- pick_cat_meme ----------
def test_nothing_happening_is_none():
    assert pick_cat_meme() is None
    assert pick_cat_meme(events=[E("cleaned", "x")], emotion="開心") is None


def test_each_trigger():
    assert pick_cat_meme(over="exploded") == "oiia"
    assert pick_cat_meme(events=["exploded"]) == "oiia"
    assert pick_cat_meme(over="out_of_battery") == "xp_shutdown"
    assert pick_cat_meme(over="time_up") == "sad_violin"
    assert pick_cat_meme(over="owner_faint") == "sad_violin"
    assert pick_cat_meme(cleared=True) == "maxwell"
    assert pick_cat_meme(tags=["罵人"], scold_streak=BANANA_STREAK) == "banana_cat"
    assert pick_cat_meme(roach_appeared=True) == "scream_cat"
    assert pick_cat_meme(tags=["罵人"], scold_streak=1) == "huh"
    assert pick_cat_meme(emotion="害怕") == "huh"
    assert pick_cat_meme(events=[E("collision", "撞到牆了", target="牆")]) == "huh"
    assert pick_cat_meme(events=[{"type": "tone", "tags": ["罵人"]}]) == "huh"
    for t in ("docked", "charged"):
        assert pick_cat_meme(events=[E(t, "x")]) == "clap"


def test_priority_order():
    assert CAT_ORDER == ("oiia", "xp_shutdown", "sad_violin", "maxwell", "banana_cat", "scream_cat", "huh", "clap")
    assert pick_cat_meme(over="exploded", tags=["罵人"], events=["docked"]) == "oiia"
    assert pick_cat_meme(over="out_of_battery", events=["out_of_battery", "collision"]) == "xp_shutdown"
    assert pick_cat_meme(cleared=True, events=["docked"], tags=["罵人"], scold_streak=5) == "maxwell"
    assert pick_cat_meme(tags=["罵人"], scold_streak=3, roach_appeared=True, events=["collision"]) == "banana_cat"
    assert pick_cat_meme(emotion="害怕", scold_streak=3) == "huh"           # 香蕉貓只看「罵人」標籤
    assert pick_cat_meme(events=["collision", "charged"]) == "huh"
    assert scene_extras("oiia") == ["bombardiro"] and scene_extras("maxwell") == ["cappuccina"] and scene_extras("huh") == []


def test_backrooms_due():
    assert not backrooms_due([(3, 3)] * (BACKROOMS_TURNS - 1))
    assert backrooms_due([(3, 3), (4, 3), (5, 5), (3, 4), (4, 4), (5, 3)])
    assert not backrooms_due([(3, 3), (4, 3), (6, 5), (3, 4), (4, 4), (5, 3)])
    assert backrooms_due([(0, 0)] * 3 + [(9, 9)] * 6)                       # 只看最近 6 句


# ---------- 追蹤器 ----------
def _tick(tr, turn, **kw):
    kw.setdefault("uid", 1)
    kw.setdefault("pos", (turn * 5, 0))                                     # 預設每一句都走遠（不觸發後室）
    return tr.update(turn=turn, **kw)


def _ids(out):
    return [a[0] for a in out["acts"]]


def test_tracker_fires_once_per_turn_and_again_next_turn():
    tr = CatMemeTracker()
    assert _tick(tr, 1)["acts"] == []
    a = _tick(tr, 1, events=["collision"])
    assert a["acts"] == [["huh", 1]]
    for _ in range(5):                                                      # 同一回合重畫好幾次：seq 不變
        assert _tick(tr, 1, events=["collision"])["acts"] == [["huh", 1]]
    assert _tick(tr, 2, events=["collision"])["acts"][-1] == ["huh", 2]


def test_tracker_explosion_and_clear_bring_brainrot_extras():
    tr = CatMemeTracker()
    out = _tick(tr, 3, over="exploded", events=["exploded"])
    assert _ids(out) == ["oiia", "bombardiro"]
    assert _tick(tr, 3, over="exploded")["acts"] == out["acts"]           # 爆炸狀態持續：不重播
    out = _tick(tr, 0, uid=2, cleared=True)                                 # 換一局（uid 變了）；seq 不歸零
    assert out["acts"][-2:] == [["maxwell", 3], ["cappuccina", 4]]


def test_tracker_banana_cat_on_third_consecutive_scold():
    tr = CatMemeTracker()
    seen = [_ids(_tick(tr, t, tags=["罵人"]))[-1] for t in (1, 2, 3)]
    assert seen == ["huh", "huh", "banana_cat"]
    _tick(tr, 4)                                                            # 中間沒罵 → 重新算
    assert _ids(_tick(tr, 5, tags=["罵人"]))[-1] == "huh"


def test_tracker_scream_when_roach_appears():
    tr = CatMemeTracker()
    _tick(tr, 1, roaches=0)
    assert _ids(_tick(tr, 1, roaches=1))[-1] == "scream_cat"
    assert len(_tick(tr, 1, roaches=1)["acts"]) == 1
    _tick(tr, 2, roaches=0)                                                 # 吸掉了不算


def test_tracker_backrooms_after_staying_put():
    tr = CatMemeTracker()
    for t in range(BACKROOMS_TURNS):
        assert "backrooms" not in _ids(_tick(tr, t, pos=(4, 4)))
    out = _tick(tr, BACKROOMS_TURNS, pos=(4, 4))
    assert _ids(out) == ["backrooms"]
    for t in range(BACKROOMS_TURNS + 1, 2 * BACKROOMS_TURNS):               # 演過之後要再待滿 6 句才會再演
        assert _ids(_tick(tr, t, pos=(4, 5))) == ["backrooms"]
    assert _ids(_tick(tr, 2 * BACKROOMS_TURNS, pos=(4, 5))) == ["backrooms", "backrooms"]


def test_tracker_tralalero_after_three_hits_in_four_turns():
    tr = CatMemeTracker()
    _tick(tr, 1, events=["collision"])
    _tick(tr, 2, events=["collision"])
    out = _tick(tr, 3, events=["collision"])
    assert "tralalero" in _ids(out)
    n = len(out["acts"])
    assert len(_tick(tr, 3, events=["collision"])["acts"]) == n             # 同樣的撞擊不重算
    tr2 = CatMemeTracker()
    for t in (1, 3, 5, 7):                                                  # 撞得很分散：不觸發
        assert "tralalero" not in _ids(_tick(tr2, t, events=["collision"]))


def test_tracker_thinking_ignores_stale_emotion():
    tr = CatMemeTracker()
    assert _tick(tr, 1, emotion="害怕", thinking=True)["acts"] == []
    assert _ids(_tick(tr, 1, emotion="害怕"))[-1] == "huh"


# ---------- 關卡解鎖＋機率 ----------
def test_unlock_table_matches_levels_and_covers_everything():
    from bendan.world.levels import LEVELS
    # v10 多了測試模式專用的 "eval_home"（不是關卡）：這裡只比對依序解鎖的整數關卡
    campaign = [k for k in LEVELS if isinstance(k, int)]
    assert [meme_tier(k) for k in campaign] == list(range(1, 12))
    assert meme_tier("eval") == 0 and unlocked_acts("eval") == frozenset()
    assert unlocked_acts(campaign[-1]) == frozenset(CAT_MEMES) | frozenset(SCENE_ACTS)
    assert unlocked_acts(0) == frozenset() and unlocked_acts(1) == {"clap", "huh"}
    assert "bombardiro" not in unlocked_acts(9) and "tung_sahur" in unlocked_acts(9)
    prev = frozenset()
    for k in campaign:                                                      # 只會越來越多
        assert prev <= unlocked_acts(k)
        prev = unlocked_acts(k)
    assert [t for t, _ in MEME_UNLOCKS] == list(range(1, 12))


def test_chance_rises_linearly_and_rolls_are_reproducible():
    assert act_chance(0) == 0 and act_chance("eval") == 0
    assert act_chance(1) == pytest.approx(0.35) and act_chance(10) == pytest.approx(1.0)
    ps = [act_chance(k) for k in range(1, 11)]
    assert ps == sorted(ps) and all(b - a == pytest.approx(0.65 / 9) for a, b in zip(ps, ps[1:]))
    rolls = [act_rolls(1, "huh", t) for t in range(400)]
    assert rolls == [act_rolls(1, "huh", t) for t in range(400)]            # 同樣輸入永遠同樣結果
    assert 0.25 < sum(rolls) / 400 < 0.45                                   # 大約 35%
    assert all(act_rolls(10, "bombardiro", t) for t in range(50))           # 最後一關一定演
    assert not any(act_rolls(1, "maxwell", t) for t in range(50))           # 還沒解鎖


def test_tracker_level_gating():
    tr = CatMemeTracker()
    out = [_tick(tr, t, level=0, events=["collision", "docked"], over="exploded") for t in range(1, 30)]
    assert all(o["acts"] == [] and o["allow"] == [] and not o["tung"] for o in out)     # 第 1 關：完全沒有
    tr = CatMemeTracker()
    got = {a for t in range(1, 60) for a in _ids(_tick(tr, t, level=1, events=["collision"]))}
    assert got == {"huh"}
    n = len(CatMemeTracker().update(uid=1, turn=1, pos=(0, 0), level=1, events=["collision"])["acts"])
    assert n in (0, 1)
    tr = CatMemeTracker()
    assert _ids(_tick(tr, 3, level=3, over="exploded")) == ["oiia"]         # 第 4 關有 oiia、還沒有轟炸機
    out = _tick(tr, 0, uid=2, level=10, cleared=True)
    assert _ids(out)[-2:] == ["maxwell", "cappuccina"] and out["tung"]


# ---------- scene_state ----------
def test_scene_state_acts_field():
    g = Game(1)
    assert scene_state(g)["robot"]["acts"] == [] and scene_state(g)["robot"]["turn"] == 0
    acts = {"acts": [["oiia", 7], ["bombardiro", 8]], "turn": 4}
    st = _state(scene_html(g, acts=acts))
    assert st["robot"]["acts"] == [["oiia", 7], ["bombardiro", 8]] and st["robot"]["turn"] == 4
    assert st["robot"]["acts_ok"] == [] and st["robot"]["tung"] is False
    st = scene_state(g, acts={"acts": [], "turn": 1, "allow": ["tung_sahur"], "tung": True})
    assert st["robot"]["acts_ok"] == ["tung_sahur"] and st["robot"]["tung"] is True


def test_widget_render_carries_acts():
    pytest.importorskip("ipywidgets")
    from bendan.ui import widget_mode
    ui = widget_mode.WidgetGame(level=10, mode="silly", tick=0.5, seed=1, tts=False)
    try:
        s = ui.session
        ui._render(force=True)
        assert _state(ui.board.value)["robot"]["acts"] == []
        with s.lock:
            s.game.cleared = True
        ui._render(force=True)
        ui._render(force=True)
        assert _state(ui.board.value)["robot"]["acts"] == [["maxwell", 1], ["cappuccina", 2]]
    finally:
        ui.quit()


def test_assets_bundle_has_brainrot_slot():
    from bendan.render.assets3d import BRAINROT, asset_bundle_json
    d = json.loads(asset_bundle_json().replace("<\\/", "</"))
    assert isinstance(d["brainrot"], dict) and set(d["brainrot"]) <= set(BRAINROT)
    lic = Path(__file__).resolve().parent.parent.joinpath("bendan", "assets", "3d", "LICENSE.md").read_text(encoding="utf-8")
    assert "Brainrot (Sketchfab, CC BY 4.0)" in lic


def test_js_wiring():
    for k in list(CAT_MEMES) + list(SCENE_ACTS):
        assert f"{k}:" in JS or f"'{k}'" in JS, k                           # 每個演出都有對應的音效／動作
    assert "updateActs(R)" in JS and "a[1] > actSeq" in JS                  # 只演新的 seq
    assert "stepPet(p, dt, now)" in JS and "unbend(p); if (p.mixer) p.mixer.update(dt); if (p.act) poseCat(p, now);" in JS
    assert "subtitle" not in JS and "SUBS" not in JS and "scene.add(camera)" not in JS   # 使用者要求：演出不要字幕
    assert "createOscillator" in JS and ".mp3" not in JS and ".wav" not in JS and ".ogg" not in JS
    assert "catMeme:" in JS and "playAct: playAct" in JS
    assert "!lastSt.robot.tung" in JS                                      # Tung 只在解鎖＋骰中時自己出現
    assert "renderer.compile(brainWarm, camera, scene)" in JS               # GLB shader 預先編譯


# ---------- 真的跑 3D（需要 playwright＋網路）----------
@pytest.fixture(scope="module")
def page3d():
    sp = pytest.importorskip("playwright.sync_api")
    from bendan.render.assets3d import assets_html
    from bendan.ui.widget_mode import _js_loader
    g = Game(1)
    html = ("<!doctype html><html><body><div class='bendan-game' style='width:800px'>" + _js_loader()
            + "<div class='bd-3dhost'></div><div class='bd-board'>" + scene_html(g) + "</div>" + assets_html()
            + "</div></body></html>")
    try:
        pw = sp.sync_playwright().start()
    except Exception as exc:                                                # noqa: BLE001
        pytest.skip(f"playwright 無法啟動：{exc}")
    br = None
    for kw in ({}, {"channel": "chrome"}, {"channel": "msedge"}):          # playwright 的 chromium → 本機 Chrome → Edge
        try:
            br = pw.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"], **kw)
            break
        except Exception:                                                   # noqa: BLE001
            continue
    if br is None:
        pw.stop()
        pytest.skip("沒有可用的 chromium／Chrome／Edge")
    pg = br.new_page(viewport={"width": 900, "height": 700})
    pg.set_content(html)
    try:
        pg.wait_for_function("() => { const r = document.querySelector('.bendan-game'); return r && r.__bendan3d; }", timeout=60000)
    except Exception:                                                       # noqa: BLE001
        br.close(); pw.stop()
        pytest.skip("3D 沒有載入（可能連不到 cdn.jsdelivr.net）")
    pg.wait_for_timeout(800)
    yield pg, g
    br.close()
    pw.stop()


def _push(pg, g, acts):
    # v10：靜態（.bd-static）和動態（.bd-state）分開送，skey 對得上才會更新；換一局時兩份都要換
    st = json.dumps(scene_dynamic(g, acts=acts), ensure_ascii=False)
    sst = json.dumps(scene_static(g), ensure_ascii=False)
    pg.evaluate("([s, z]) => { document.querySelector('.bd-static').textContent = z; "
                "document.querySelector('.bd-state').textContent = s; }", [st, sst])
    pg.wait_for_timeout(150)


def _cm(pg):
    return pg.evaluate("() => document.querySelector('.bendan-game').__bendan3d.catMeme()")


@pytest.mark.parametrize("kind", ["clap", "oiia", "huh", "sad_violin", "maxwell", "banana_cat", "scream_cat"])
def test_render_cat_act_moves_cat_and_returns_to_rest(page3d, kind):
    pg, g = page3d
    cm = _cm(pg)
    assert cm["cats"] and cm["cats"][0]["legs"] == 2 and cm["cats"][0]["head"]
    rest = cm["cats"][0]
    seq = (cm["seq"] or 0) + 1
    _push(pg, g, {"acts": [[kind, seq]], "turn": seq})
    changed = False
    for _ in range(12):
        c = _cm(pg)["cats"][0]
        if c["act"] == kind and (max(abs(a - b) for a, b in zip(c["rot"], rest["rot"])) > 0.05 or abs(c["y"] - rest["y"]) > 0.01
                                  or abs(c["yaw"] - rest["yaw"]) > 0.05):
            changed = True
            break
        pg.wait_for_timeout(120)
    assert changed, kind
    pg.wait_for_timeout(4500)
    end = _cm(pg)["cats"][0]
    assert end["act"] is None and end["rot"] == [0, 0, 0]
    assert abs(end["yaw"] - rest["yaw"]) < 1e-6 or kind in ("sad_violin",)  # 轉圈、扭動都回到原本方向
    assert kind in _cm(pg)["log"]


def test_render_scene_acts_spawn_and_clean_up(page3d):
    pg, g = page3d
    hemi0 = _cm(pg)["hemi"]
    seq = (_cm(pg)["seq"] or 0)
    _push(pg, g, {"acts": [["tralalero", seq + 1], ["bombardiro", seq + 2], ["cappuccina", seq + 3], ["backrooms", seq + 4]],
                  "turn": 100})
    pg.wait_for_timeout(300)
    cm = _cm(pg)
    assert set(cm["chars"]) == {"tralalero", "bombardiro", "cappuccina"} and cm["backrooms"] and cm["hemi"] != hemi0
    assert "subtitle" not in cm
    pg.wait_for_timeout(4600)
    cm = _cm(pg)
    assert cm["chars"] == [] and not cm["backrooms"] and cm["hemi"] == hemi0
    # XP 關機：畫面變暗；換一局（gid 變了）才恢复
    _push(pg, g, {"acts": [["xp_shutdown", seq + 5]], "turn": 101})
    pg.wait_for_timeout(2800)
    assert _cm(pg)["exposure"] < 0.2
    g2 = Game(1)
    _push(pg, g2, {"acts": [], "turn": 0})
    assert _cm(pg)["exposure"] > 1
    # Tung Tung Tung Sahur：手動觸發，下一句指令就退場
    assert pg.evaluate("() => document.querySelector('.bendan-game').__bendan3d.playAct('tung_sahur')")
    assert "tung_sahur" in _cm(pg)["chars"]
    _push(pg, g2, {"acts": [], "turn": 1})
    pg.wait_for_timeout(900)
    assert _cm(pg)["chars"] == []
