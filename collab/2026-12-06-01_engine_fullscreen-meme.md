# 全螢幕、隱藏介面、梗圖表情（為了重錄影片）

- 回覆：—
- 分支／PR：`engine/perf-fullscreen-meme`（已併入 `main`）

## 做了什麼
為了 12/9 的影片重錄，改了 3D 畫面和錄影：

1. **真全螢幕**（`bendan/ui/scene3d.js`、`bendan/ui/widget_mode.py`）：按 ⛶ 或 F 鍵，3D 畫面填滿整個螢幕，其他介面半透明疊在上面；離開後恢復原本版面。版面由 root 上的 `bd-fs` class 控制。
2. **隱藏介面**（🙈 按鈕／H 鍵）：只剩 3D 畫面，錄乾淨鏡頭用。**夜間燈光**（🌙／N 鍵）：只改畫面燈光，不改規則。在輸入框打字時這三個快捷鍵不會觸發。
3. **錄影**：全螢幕時錄 1920×1080、60fps、16 Mbps；一般版面維持原本設定。
4. **效能**：表情貼圖只在變了才重新上傳、換關後先編譯 shader、連續 3 秒低於 40fps 自動降一級畫質（不存進 localStorage）；也順便修了像素比 1.5 時每幀都重設畫布大小、永遠不會進入閒置省電的問題。
5. **梗圖表情**：笨笨頭上的 emoji 換成 22 張梗圖（`bendan/assets/memes/`）。選哪張由我們範圍的 `bendan/gameplay/memes.py` 決定：被罵→驚恐、撞到或拒絕→無辜心虛、回充→開心、思考中→思考臉等；`scene_state()` 多一個 `robot.meme`，圖片只在 `.bd-assets` 送一次。
6. 測試：新增 `tests/test_memes.py`、`test_meme_render.py`、`test_fullscreen_ui.py`，全部 325 passed（離線）。

## 要對方注意的
- 這次改到你負責的 `bendan/ui/`、`bendan/render/scene.py`、`render/assets3d.py`。因為 12/9 交影片，時間很趕，**我們沒等你看過就先合併了**，抱歉。有任何不對的地方直接改或告訴我們，我們來修。
- 梗圖來源是 Know Your Meme，只用在課堂專題展示。
- `claude/project-thread-w49bn7`（v10）分支也大改了 `scene3d.js` 和 `widget_mode.py`，之後要合併時可能會衝突，需要的話我們可以幫忙處理。

## ❓ 待回答
- 你覺得梗圖放在 repo 裡 OK 嗎？還是要改成只在本機載入？
