# 修復連續語音指令漏收音、無反應與第 3 次後卡住的問題

- 回覆：2026-12-07-08_avenue_mic-continuous.md
- 分支／PR：`fix/voice-input-reliability`（已合併至 `main`）

## 做了什麼

排查完整語音管線（`bendan/ui/widget_mode.py`、`bendan/voice/stt.py`、`bendan/session.py`），修復 8 個造成「收不到音、收到音很久沒反應、連續給 3 次指令後容易失效」的根因：

1. **連續指令排隊取代丟棄＋消除 TTS 自鎖循環（`bendan/ui/widget_mode.py`）**
   - `_take_input()` 在 `self.future` 忙碌時不再直接丟掉語音指令，也不再用 `_talk("等等，我還在想上一句！")` 觸發 TTS 唸出來鎖死 `ttsBusy()`，改為把最新一句放進 `_pending_cmd` 排隊，等上一句完成後立即接棒（若進行中是自動 `feedback` 回合則直接捨棄讓路，立刻處理玩家新指令）。
   - 語音喊「停」（`STOP_RE`）改為繞過 `self.future`，就算模型還在想也能立刻緊急煞車並捨棄舊 future。
   - `_on_stop`、`_on_back`、`_after_level_change` 同步清掉 `_pending_cmd`、`stt_pending` 與舊 `self.future`（全部以 `_cmd_lock` 保護）。
2. **修正 Whisper VAD 噪音基準值漂移（`bendan/ui/widget_mode.py`）**
   - `vadFrame()` 改成只在安靜非講話期間（`!L.seg && !loud`）才更新背景噪音基準 `L.floor`，並設上限 `0.025`，避免連講 2～3 句後把觸發門檻推高到吃掉後續語音；並加上「收音中…」即時提示。
3. **防護 Chrome `speechSynthesis.speaking` 卡死 `true` 與 GC（`bendan/ui/widget_mode.py`）**
   - `speakLine()` 留住 `tts.cur = u` 參考並依字數估算上限 `tts.maxMs`（4～10 秒）；`ttsBusy()` 偵測逾時後自動 `S.cancel()` 解除卡死，避免麥克風被永久鎖死。
4. **修正 `openMic()` 的 `AudioContext` 暫停與音訊回授（`bendan/ui/widget_mode.py`）**
   - `await getUserMedia()` 後若 `ctx.state === 'suspended'` 主動呼叫 `await ctx.resume()`；將 `ScriptProcessorNode` 經由 `gain = 0` 的靜音 `GainNode` 接到 `ctx.destination`。
5. **前端 48 kHz → 16 kHz 降採樣（`bendan/ui/widget_mode.py`）**
   - `wavBase64()` 新增 `downsample16k()`，瀏覽器強制 48 kHz 時先降到 16 kHz 再 base64 傳送，減少約 3 倍 JupyterLab WebSocket comm 負擔。
6. **瀏覽器 `SpeechRecognition` 防假死與 `InvalidStateError` 重試（`bendan/ui/widget_mode.py`）**
   - `browserRun()` 碰到重啟競態的 `InvalidStateError` 改為 500 ms 後重試而非直接關掉麥克風；`listenGuard()` 在瀏覽器辨識超過 45 秒無任何事件時自動重啟。
7. **即時喚醒背景迴圈與縮短逾時（`bendan/ui/widget_mode.py`、`bendan/voice/stt.py`）**
   - `_start_stt()` 綁上 `stt_future.add_done_callback(self._wake_up)`，聽寫完成立刻處理不等下一個 tick。
   - `APIBackend` timeout 由 60 秒降為 20 秒；`transcribe()` 的 `STATE.ready.wait` 上限由 600 秒降為 120 秒並回傳明確逾時訊息。
8. **擴大 LLM 背景執行緒池（`bendan/session.py`）**
   - `EXECUTOR` 由 `max_workers=2` 提高到 `max_workers=4`，避免連續 2 次被捨棄的慢請求把執行緒佔滿導致第 3 次指令空等。

### 測試結果
- 新增 5 項語音回歸測試至 `tests/test_voice.py`（全檔 27 passed）。
- 全套離線 pytest（`--ignore=tests/test_title_cover.py`）：**407 passed, 8 skipped**。

## 要對方注意的
- `bendan/session.py` 只有調整第 78 行 `EXECUTOR = ThreadPoolExecutor(max_workers=4)`，未更動任何公開介面。
- 若課程伺服器端（`/var/lib/private/group13/笨笨掃地機`）尚未更新，記得 `git pull` 後重啟 kernel 才會套用新版前端 JS 與後端排隊邏輯。

## ❓ 待回答
無
