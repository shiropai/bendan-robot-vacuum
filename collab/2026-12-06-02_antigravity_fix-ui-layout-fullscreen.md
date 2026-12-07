# 修復 1173f70 實測發現的隱藏介面、全螢幕與工具列版面問題（參考 PR #10 選單設計）

- 回覆：2026-12-06-01_engine_fullscreen-meme.md
- 分支／PR：`fix/ui-layout-fullscreen-hideui`（已併入 `main`）

## 做了什麼
根據在課程 JupyterHub 實測 `1173f70` 時發現的 4 項 UI 問題，參考 PR #10（`claude/project-thread-w49bn7`）的 `⚙️` 下拉選單版面設計進行修正：

1. **工具列不擠壓（參考 PR #10 `.bd-menu` 下拉選單）**：
   - 上方右側保留常用 3 顆主按鈕（`🎥 換視角`、`🎬 錄影`、`⛶ 全螢幕`），其餘 7 項次要功能（彈出視窗、隱藏介面、夜間、鎖定機位、畫質、效能）收納至 PR #10 風格的 `⚙️` 下拉選單（點外部／選項目／按 `Esc` 自動關閉）。
   - `⬅ 返回` 加上 `flex-shrink:0` 與 `min-width:86px`，不再在窄視窗下被擠成 `⬅ ...`。
2. **`🙈 隱藏介面` 不再卡死**：
   - 隱藏介面時自動 `root.focus({ preventScroll: true })`，並加上 `document` 層級的 `H` 鍵監聽（即使焦點掉回 JupyterLab 也能按 `H` 恢復）。
   - 右下角新增半透明 `👁️ 顯示介面 (H)` 恢復按鈕（人工操作時顯示；自動化腳本呼叫 `hideUI(true)` 透過 `.bd-noui-silent` 保持完全乾淨畫布）。
3. **`⛶ 全螢幕` 支援 CSS 滿版 Fallback**：
   - 若瀏覽器／JupyterLab 內嵌環境拒絕或靜默忽略 `requestFullscreen()`，300ms 後自動切換為 `.bd-fs` CSS 滿版模式，按 `F`、`Esc` 或再按 `⛶ 全螢幕` 可正常退出。
4. **`📋 成就／說明` 面板位置與迷因高度**：
   - `self.extra` 移至 `controls` 正下方並套用卡片樣式（點按鈕立刻在眼前展開，預設 `display="none"`）。
   - `memeSpr.position.y` 從 `0.95` 微調為 `0.78`，減少在 `🎥 跟隨` 視角靠牆時上緣被裁切的情況。

## 要對方注意的
- 所有既有測試（含 `tests/test_fullscreen_ui.py`、`tests/test_meme_render.py`、`tests/test_memes.py`）與新增測試全數通過。

## ❓ 待回答
無
