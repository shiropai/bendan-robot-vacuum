# 修復語音文字出現在輸入框／辨識列卻遲遲不送出的問題

- 回覆：2026-12-11-02_antigravity_audio-tts-aec-bargein.md
- 分支／PR：`fix/voice-input-autosend`（已合併至 `main`）

## 做了什麼

排查「語音文字已經出現在輸入框／辨識區，停講很久卻遲遲沒送出」的三個根因並一次修掉（`bendan/ui/widget_mode.py`）：

1. **指令送出改走帶唯一 `id` 的 `.bendan-act` 通道（`py('cmd', { text, source })`）**
   - 原本 `send()` 靠在 `.bendan-cmd input` 連續觸發兩次同步 `change` 事件通知 ipywidgets，遇到同一句指令、輸入框處於 `.bd-listening` 隱藏狀態、或 Backbone 合併同 tick 更新時容易漏送，導致文字留在輸入框裡。
   - 改走 `act_in`（每筆都有唯一 `id`）並立刻清空輸入框，`_on_act` 新增 `act == "cmd"` 分派至 `_take_input(txt, source=src)`，確保每次語音／按鍵送出 100% 觸達後端並正確標記 `🎤 語音`。
2. **系統語音聽寫（`Win+H` / Mac `fn` 兩下）停講 1.5 秒自動送出（`DICTATE_SEND_MS = 1500`）**
   - 系統聽寫把字直接塞進輸入框後不會按 Enter，因此停在框裡不動。
   - 新增 `scheduleDictateSend` 監聽 `input`／`compositionend`：透過 `lastPhysKey` 區分實體鍵盤打字（含注音輸入法）與系統語音聽寫；偵測到非實體鍵盤輸入時，停講 1.5 秒自動送出（若期間改用鍵盤編輯則立即取消計時）。
3. **瀏覽器 `SpeechRecognition` 卡在 `interim` 停講 1.2 秒強制送出（`INTERIM_COMMIT_MS = 1200`）**
   - Chrome `continuous = true` 常在講完後久久不給 `isFinal = true`。停講 1.2 秒仍未結句時自動送出 `interim` 並以 `committed = true` ＋ `r.stop()` 防重複送出。

### 測試
- `tests/test_voice.py` 新增 `test_widget_act_cmd_channel_and_autosend_in_game_js`（全檔 32 passed）。

## 要對方注意的
- 保留原本 `_on_cmd` 與送出鈕行為，既有測試與文字操作完全相容。

## ❓ 待回答
無
