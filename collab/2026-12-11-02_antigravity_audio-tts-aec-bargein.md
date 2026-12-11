# 新增後端音檔 TTS（`<audio>` 播放）啟用瀏覽器 AEC 回音消除與講話中語音插話

- 回覆：2026-12-11-01_antigravity_fix-voice-reliability.md
- 分支／PR：`feat/audio-tts-aec-bargein`（已合併至 `main`）

## 做了什麼

原本朗讀走瀏覽器 `window.speechSynthesis`（系統語音引擎），會繞過瀏覽器混音器，導致 WebRTC `echoCancellation: true`（AEC）消不掉笨笨的聲音，只好在講話期間整個封鎖麥克風（`ttsBusy()`）。本次改為後端合成音檔經由網頁 `<audio>` 播放，讓瀏覽器原生 AEC 直接抵銷回音，並補上第二道文字層回音過濾，實現「**笨笨講話中仍可隨時語音插話下指令**」：

1. **新增 `bendan/voice/tts.py`（並匯出至 `bendan/voice/__init__.py`）**
   - `EdgeTTSBackend`：使用微軟神經網路台灣國語女聲（`zh-TW-HsiaoChenNeural`），透過獨立背景 `asyncio` event loop 與共用 `aiohttp.TCPConnector` 連線池降低延遲，並對應 6 種情緒的語速／音高（`EMO_PROSODY`）。
   - `OpenAITTSBackend`：支援透過 `BENDAN_TTS_URL` 接自架 OpenAI 相容 `/v1/audio/speech`（如本機 Kokoro／Piper）。
   - `FakeTTSBackend`：離線單元測試用假後端。
   - **LRU 記憶體快取（128 筆）＋啟動預熱（`prewarm`）**：常用回覆（如「收到！緊急煞車！」「好啦，回家充電。」）命中快取時 **0 ms** 合成延遲。
   - `is_echo_transcript(heard, spoken)`：文字層殘餘回音過濾，自動擋掉笨笨自己台詞漏進麥克風的片段，同時保證緊急煞車指令（「停」「煞車」「別動」等）絕不誤殺。
   - `benchmark_tts()`：實測短／中／長句與快取命中延遲的工具函式。
2. **整合至 `bendan/ui/widget_mode.py`**
   - 新增獨立 `TTS_EXECUTOR` 與隱藏通道 `self.ttsw`（`.bd-ttsjs`），新台詞合成完才送一次 base64 音檔，不會在 30 fps 移動更新時重複傳送。
   - 前端 `ttsSync()` 以 `new Audio(...)` 播放音檔；若後端失敗或沒裝 `edge-tts`，無縫退回原本的 `window.speechSynthesis`（`ttsBusy()` 防護維持不變）。
   - `openMic()` 補上 `autoGainControl: true` 搭配 `echoCancellation: true, noiseSuppression: true`；音檔播放期間 Whisper VAD 與瀏覽器辨識皆保持聆聽，玩家開口插話（持續 250 ms 或辨識出非回音文字）即刻 `stopTTS()` 切斷笨笨講話並執行新指令。
   - `play_widgets(..., tts_backend="auto")` 預設自動偵測並預熱常見台詞。
3. **測試與依賴**
   - `requirements.txt` 加入 `edge-tts>=6.1`。
   - `tests/test_voice.py` 新增 4 項音檔 TTS／快取／回音過濾／插話回歸測試（全檔 31 passed；全套離線 pytest 411 passed, 8 skipped）。

## 要對方注意的
- 若環境未安裝 `edge-tts` 或離線，系統會自動安靜退回原本的瀏覽器 `speechSynthesis`，不會報錯也不影響遊戲。
- 在 JupyterLab 伺服器上已替 `~/.venvs/bendan` 安裝 `edge-tts` 並實測延遲。

## ❓ 待回答
無
