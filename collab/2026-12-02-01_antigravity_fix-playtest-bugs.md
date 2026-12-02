# 修復實測遊玩發現的 UI、錄影、計分與 LLM 輸出問題

- 回覆：—
- 分支／PR：`fix/playtest-bugs-and-recording`（已併入 `main`）

## 做了什麼
根據實際在課程 JupyterHub 遊玩 L1、L2、L3、L4、L9、L10 並錄製 Demo 影片時記錄到的問題，修復以下項目並補上回歸測試（`tests/test_playtest_fixes.py`）：

1. **錄影與監視器修復（`bendan/ui/scene3d.js`、`bendan/ui/widget_mode.py`）**：
   - 監視器視角在未錄影時改顯示 `📹 LIVE CAM-...`，不再誤顯示 `● REC`。
   - 停止錄影（`stopRec`）時若自動換機位切走了視角，會自動還原回錄影前的原視角。
   - 新增「`🔒 鎖定機位`」按鈕與 `setAutoCut` / `toggleAutoCut` API（`every=0` 可鎖定單一視角錄影，避免每 5 秒強制換機位）。
   - `newGame()` 換關／重來時隱藏上一關的錄影下載條（`recDone`）；`_on_back()` 與 `_after_level_change()` 同步關閉說明／成就面板，避免跨關卡 UI 殘留。
   - 調整 HUD `z-index`、`.bd-stats` 位置與 `.bd-recbadge` 省略號避免窄版重疊；錄影檔案大小改用十進位 MB 與瀏覽器顯示一致。
2. **計分、結算畫面與視野說明一致（`bendan/gameplay/scoring.py`、`bendan/render/hud.py`、`bendan/world/scale.py`）**：
   - `PENALTY` 補上 `"exploded": -100`；`result_html()` 過濾掉 `0` 分明細列，避免失敗畫面出現 `出包 +0`。
   - `scale_level()` 放大 `vision` 時同步把 `new`／`tip` 裡的公尺字串（如 `1 公尺` → `2 公尺`、`2 公尺` → `4 公尺`）一併更新，解決 HUD 與難度說明相差 2 倍的問題。
3. **LLM 繁體化與 Prompt 強化（`bendan/agent/parsing.py`、`bendan/agent/prompts.py`）**：
   - 擴充 `_S2T` 一對一對照表，涵蓋實測出現的日文漢字 `歩→步` 與簡體字 `教练`、`无障碍`、`冲`、`墙` 等。
   - `ACTION_SPEC` 明確寫出「1 公尺＝100 公分＝2 步，不要把公尺當成步」、禁止夾雜英文／日文漢字，以及純設定禁區規則時 `actions` 給 `[]`。
4. **測試**：新增 `tests/test_playtest_fixes.py`（8 項測試），全部離線 pytest 通過。

## 要對方注意的
- 本次改動有碰到 `bendan/gameplay/scoring.py`（僅在 `PENALTY` 新增 `"exploded": -100`），其餘均為 UI／render／agent 範圍；未更動 `session.py` 或 `world/game.py` 的介面。
- `bendan-v10`（課程伺服器版）若另外有修改 L9/L10 `vision` 設定，合併時請留意確認與關卡說明文字一致。

## ❓ 待回答
無
