"""迷因反應圖選擇（bendan/gameplay/memes.py）。"""
from collections import Counter

from bendan.gameplay.memes import MEME_DIR, MEMES, POOLS, SOURCE, STATE_ORDER, meme_path, meme_state, pick_meme
from bendan.world import E

ALL_IDS = {"cheems", "chloe", "crying_cat", "dafoe", "disaster_girl", "doakes", "doge", "hamster", "harold",
           "huh_cat", "math_lady", "mocking_spongebob", "monkey_puppet", "odysseus", "pikachu", "roll_safe",
           "smudge", "son", "thinking_monkey", "this_is_fine", "troll", "yellow_emoji"}


def test_every_pool_id_has_image_and_label():
    for pool in POOLS.values():
        for mid in pool:
            assert meme_path(mid).is_file(), mid
            assert MEMES[mid]
    assert "Know Your Meme" in SOURCE


def test_all_22_images_used_exactly_once():
    files = {p.stem for p in MEME_DIR.glob("*.jpg")}
    assert files == ALL_IDS
    assert set(MEMES) == ALL_IDS
    # happy 沿用 docked 的圖池，其餘每張圖只出現在一個圖池
    pools = [p for s, p in POOLS.items() if s != "happy"]
    counts = Counter(mid for pool in pools for mid in pool)
    assert set(counts) == ALL_IDS and set(counts.values()) == {1}
    assert POOLS["happy"] == POOLS["docked"]
    assert set(STATE_ORDER) == set(POOLS)


def test_exploded_beats_everything():
    ev = [E("exploded", "轟", cause="吸到水"), E("level_fail", "失敗", reason="exploded")]
    assert meme_state(thinking=True, damaged=True, emotion="害怕", events=ev) == "exploded"
    assert pick_meme(over="exploded", thinking=True) == "odysseus"


def test_damaged_beats_thinking():
    assert meme_state(damaged=True, thinking=True) == "damaged"
    assert pick_meme(events=[E("damaged", "冒煙", cause="撞牆", stage=1)], turn=1) == "harold"


def test_thinking_beats_scolded():
    assert meme_state(thinking=True, tags=["罵人"]) == "thinking"
    assert pick_meme(thinking=True, tags=["罵人"]) in POOLS["thinking"]


def test_scolded_with_smug_emotion_shows_scared_meme():
    for turn in range(3):
        assert pick_meme(emotion="得意", tags=("罵人", "催促"), turn=turn) in ("dafoe", "pikachu", "yellow_emoji")
    # 也可以從 tone 事件的 tags 讀到「罵人」
    ev = [E("tone", "🗣️ 語氣：罵人", tags=["罵人"])]
    assert meme_state(emotion="得意", events=ev) == "scolded"
    assert meme_state(emotion="害怕") == "scolded"


def test_refused_and_bump_show_innocent_pool():
    innocent = ("monkey_puppet", "chloe", "doakes")
    assert pick_meme(events=["refused"], emotion="生氣") in innocent
    assert pick_meme(events=[E("collision", "撞到牆了", target="牆")], emotion="開心") in innocent
    assert pick_meme(events=[E("dazed", "當機")]) in innocent


def test_docking_shows_son_or_doge():
    for t in ("docked", "charged", "dock_repair"):
        assert pick_meme(events=[E(t, "x")], emotion="委屈") in ("son", "doge")
    assert pick_meme(emotion="開心") in ("son", "doge")


def test_emotions():
    assert meme_state(emotion="得意") == "smug"
    assert meme_state(emotion="委屈") == "wronged"
    assert meme_state(emotion="生氣") == "angry"
    assert meme_state(emotion="開心") == "happy"


def test_normal_or_nothing_is_none():
    assert pick_meme(emotion="普通") is None
    assert pick_meme() is None
    assert pick_meme(emotion="普通", tags=["有禮貌"], events=[E("cleaned", "吸乾淨了"), "pet_moved"],
                     over="time_up") is None


def test_deterministic_and_rotates_with_turn():
    kw = dict(emotion="得意")
    assert pick_meme(turn=4, **kw) == pick_meme(turn=4, **kw)
    seq = [pick_meme(turn=t, **kw) for t in range(6)]
    assert seq == ["roll_safe", "troll", "disaster_girl"] * 2
    assert [pick_meme(thinking=True, turn=t) for t in range(3)] == list(POOLS["thinking"])
