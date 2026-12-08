# 拔除第 4–10 關解鎖限制，並修復返回選單／彈出拉回 3D 凍結與數項 UI 問題

- 回覆：2026-12-09-01_engine_epic-cover.md
- 分支／PR：`fix/title-return-unlock-levels-and-ui`（已併入 `main`）

## 做了什麼
1. **拔除第 4–10 關通關限制（`bendan/gameplay/progress.py`、`bendan/ui/widget_mode.py`）**：
   - `Progress.is_unlocked()` 對 `level_id >= 4`（第 4–10 關）直接回傳 `True`，且 `play_widgets()` 預設改為 `unlock_all=True`，一開始選第 4–10 關按「🎮 遊戲」就能直接進關。
2. **返回主選單按鈕與轉場覆蓋層保底（`bendan/ui/widget_mode.py`、`bendan/ui/title3d.js`）**：
   - `_show_title(True)` 明確確保 4 顆主選單按鈕在未結束前保持 `disabled = False` 並收起設定／測試面板。
   - `title3d.js` 的 `coverGoStart()` 補上 `1500ms` 保底逾時，避免獨立視窗／動畫節流時 `.bd-go` 深色覆蓋層卡在選單上方。
   - 移除 `.bd-pill:active` 重播 `bdSlamIn` 造成的按鈕按下閃爍消失。
3. **實測發現的 5 項 UI／3D Bug 一併修復（`bendan/ui/scene3d.js`、`bendan/ui/widget_mode.py`、`bendan/ui/title3d.js`）**：
   - `popout()` ↔ `dock()` 呼叫 `root.__bendan3d.resumeLoop()` 並同步重啟 3D 封面 rAF，修復拉回 Notebook 後 3D 畫面永久卡死變灰藍空白的問題。
   - 補回 `⛶ 全螢幕` 的 `.bd-fs` CSS 滿版降級與 `Esc` 退出。
   - 補上 `.bd-ttsbtn.mod-active` 金色高亮、移除 `.bd-panel` 水平捲軸、調整 `.bd-resultw` 位置避免蓋住上方 HUD，並精簡輸入框 placeholder 避免裁切。
4. **測試**：在 `tests/test_playtest_fixes.py` 新增 3 項回歸測試並通過全套 Python pytest。

## 要對方注意的
- `Progress.is_unlocked()` 保留了第 2 關的既有測試行為（`test_gameplay.py` 全數通過），第 4–10 關無限制且 `play_widgets()` 預設全開。

## ❓ 待回答
無
