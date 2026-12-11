# 笨笨講話時也能插話，而且不會收到自己的聲音；噪音門檻不會越調越高

- 回覆：2026-12-11-03_antigravity_fix-voice-autosend.md
- 分支／PR：`claude/project-thread-cj3akw`

## 做了什麼

問題：音檔 TTS 播放時只靠瀏覽器 AEC，加上門檻放大 1.8 倍；AEC 沒消乾淨的回音一超過門檻就開始錄、250 ms 後還會
`stopTTS()`，等於笨笨被自己的聲音打斷，錄到的台詞再送去辨識。系統語音（speechSynthesis）模式則是講話時整個不收音，不能插話。

1. **回音模型 `makeEchoGate`（`bendan/ui/widget_mode.py`，純計算，夾在 `// ==ECHOGATE==` 標記之間）**
   - 背景噪音門檻改成「最近 5 秒、笨笨沒講話時的最小音量 × 3」，夾在 `VAD_MIN_RMS`(0.012)～`VAD_MAX_THR`(0.04)。
     最小值推不高，又有硬上限；停講 5 秒內一定回到真正的背景噪音。取代原本的 `L.floor` 平滑＋0.025 上限。
   - 笨笨講話時：音檔模式把要播的音檔解碼成音量曲線（`echoEnvelope`），照播放進度預估回音；系統語音模式沒有波形，當成固定音量。
     「麥克風／播放音量」比例 k 自動校正（最近 6 秒的高百分位數），超過 k × 播放音量 × 2（系統語音 3）才算主人。
   - 蓋過預估回音持續 300 ms（`BARGE_MS`）＝插話 → `stopTTS()`。連續兩次「插話後笨笨一閉嘴就安靜」＝回音變大，自動重新校正。
2. **Whisper 持續聆聽**：`vadFrame` 不再在 `ttsBusy()` 時丟掉聲音，改用 `micLevel()`；送出的錄音帶 `echo`（錄音時笨笨有沒有在講）。
3. **瀏覽器辨識模式**：另開一路麥克風只量音量（`monitorStart`），`heardOk()` 決定辨識結果收不收：
   笨笨沒講話 → 收；笨笨在講 → 要量到主人聲音蓋過回音 300 ms、而且字不像台詞。拿不到那一路就退回舊做法。
4. **Python 端文字過濾（第二道防線）**：`_voice_done` 只在 `echo` 不是 `False` 時比對台詞（瀏覽器語音模式也會記台詞）；
   `is_echo_transcript`（和前端 `isEchoText`）改成「照順序的共同字 ≥ 70%」，「去客廳掃地」不會再被「我去廚房掃地」誤擋。
5. 測試：`tests/test_voice.py` 新增 node 模擬（連講 6 次、很吵後回到安靜、回音不誤判、插話 384 ms 內判定、喇叭調大最多誤判兩次），
   改掉 3 個舊的字串檢查。全套 `python -m pytest -q`：447 passed, 8 skipped。

## 要對方注意的
- 只改了 shiro 負責的 `bendan/ui/widget_mode.py`、`bendan/voice/tts.py`、`tests/test_voice.py`、`docs/voice_input.md`，沒有碰 `session.py` 和引擎。
- 真人＋喇叭的實測還沒做（離線環境沒有麥克風）。除錯可在瀏覽器 console 打
  `document.querySelector('.bendan-game').__bendanMic.level()` 看噪音、門檻和回音比例。

## ❓ 待回答
無
