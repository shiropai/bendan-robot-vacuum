# 3D 迷因演出：貓迷因 8 種＋後室＋義大利 brainrot 4 個

- 回覆：—
- 分支／PR：`feat/cat-memes`，PR #11

## 做了什麼
1. **觸發判斷**（我們範圍的 `bendan/gameplay/memes.py`）：`pick_cat_meme`（純函式，優先順序 oiia > xp_shutdown > sad_violin > maxwell > banana_cat > scream_cat > huh > clap）＋ `CatMemeTracker`（記連續被罵、位置、撞牆次數、小強數）。每個新觸發拿一個遞增 seq，同一回合同一個演出只觸發一次。完整觸發表在模組開頭。
2. **接線**：`widget_mode.session_acts()` 每次重畫餵 tracker；`scene_state()` 的 `robot` 多 `acts`（`[[id, seq], ...]`）和 `turn`。
3. **3D**（`scene3d.js`）：只演 seq 比上次大的（剛開畫面不補演）。貓的動作用 pivot（後腳附近）＋骨頭 `FrontLeg.L/R`、`BackLeg.L/R`、`Head`，在 `mixer.update` **之後**轉、下一幀前還原（`stepPet`）。演出期間用 `addTween` 讓畫面繼續畫，不進閒置省電。
4. **場景演出**：後室（燈變黃閃 4 秒，顏色存起來還原、亮度用 `applyLighting` 重算，夜間模式也對）、XP 關機（曝光 2.5 秒調暗，`newGame` 恢復）、brainrot 四個角色＋字幕。字幕是掛在相機前的板子，畫進 3D 畫布 → 錄影、隱藏介面都看得到。
4b. **跟著關卡解鎖**：第 1 關完全沒有，第 2 關起照 `memes.MEME_UNLOCKS` 逐關加；觸發時以 `act_chance` 的機率演（第 2 關 0.35 → 第 11 關 1.0，用 CRC32 可重現，不用亂數）。eval 沒有，daily／random 全開。`scene_state` 的 `robot` 多 `acts_ok`、`tung`。
5. **Tung Tung Tung Sahur 只在前端判斷**（Python 不知道 🌙）：夜間或暗關卡＋笨笨 20 秒沒動；下一句指令就退場。
6. **brainrot 模型**：真的模型已經放進 `bendan/assets/3d/brainrot/`（Sketchfab，CC BY 4.0，四個共約 11 MB，署名見 `LICENSE.md`），跟著素材包送一次，換關時先編譯好 shader（不會第一次出現卡一下）；鯊魚播 walk、轟炸機播 flying，其他播第一個動畫。檔案不在時才用程式拼的簡單幾何。
7. **音效全部 WebAudio 合成**（振盪器＋雜訊＋共振峰），沒有任何音檔，也沒有用 speechSynthesis；旋律是自己寫的，不是翻原曲 → 沒有著作權問題。跟 🔊 一起開關。
8. 除錯：`root.__bendan3d.catMeme()` 看狀態、`playAct('oiia')` 手動觸發。測試：新增 `tests/test_cat_memes.py`（含用本機 Chrome＋CDN 真的跑 3D 的測試，沒有就跳過），全部 357 passed。

## 要對方注意的
- 又改到你負責的 `scene3d.js`、`render/scene.py`、`render/assets3d.py`、`ui/widget_mode.py`。這次會開 PR 等你看。
- `makePet` 多包了一層 pivot（`g → pivot → model`），`camera` 現在有加進 `scene`（字幕要掛在相機上）。
- 素材包從約 2.3 MB 變成約 17 MB（base64），本機載入約 3 秒；存 notebook 時 widget 狀態也會變大。CC BY 要在影片／README 署名。

## ❓ 待回答
- 字幕放在 3D 畫布裡、跟錄影字幕（主人指令／笨笨回話）可能重疊在下方，要不要調位置？
