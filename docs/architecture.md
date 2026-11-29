# 🏗️ 系統架構

## 分層

```
┌──────────────────────── ui/ ────────────────────────┐
│  widget_mode.play_widgets()（獨立遊戲視窗／🧪 測試）  text_mode.play()  scripts/play_cli.py │
└───────────────┬─────────────────────────────────────┘
                │ 玩家指令 / 畫面更新
┌───────────────▼──────── session.py ─────────────────┐
│ preprocess → think（背景執行緒）→ apply → tick → feedback │
│        │            │                  │             │
│   gameplay/      agent/             world/           │
│   語氣 計分 星級   Prompt 記憶 驗證    地圖 引擎 事件   │
│   突發事件 成就      │              步數上限 停電        │
│   恍神 記性差        │                                 │
│                   llm/（課程 API ／ FakeLLM）          │
└─────────────────────────────────────────────────────┘
          render/（3D 世界狀態 JSON → 前端 Three.js、俯視 SVG、HUD、ASCII）   evaluation/（指標、🧪 測試模式、圖表）
```

**原則：只用結構化資料溝通。** Agent 給「動作清單」（JSON），遊戲回「事件清單」（dict），
玩法系統只讀事件、只改自己的數值或呼叫 `game.fail()`。所以：

- `world/` 完全不知道 LLM 存在 → 可以單獨測試、換成 pygame 也不用動
- `agent/` 只讀世界狀態、不改世界 → `think()` 可以安全地丟到背景執行緒
- `gameplay/` 可以整個關掉（`Session(gameplay=False)`）→ 評估時公平比較模型

## 一個回合的資料流（v10）

```
"笨蛋快點前進 1.5 公尺"
  │ session.preprocess
  ├─ gameplay.analyze_tone → Tone(tags=[罵人, 催促]) → 事件 {"type": "tone"}（只決定台詞，不擋指令）
  ├─ agent.update_rules_from_text（禁區）
  └─ _command_cost（有的關卡每句話花步數；步數用完 → 失敗）
  │ session.think（ThreadPoolExecutor）
  ├─ agent.build_messages：人設＋賣蠢強度（關卡）＋ACTION_SPEC＋世界描述＋記憶＋【主人的語氣】（要頂嘴，但動作照做）
  ├─ llm.chat（串流）→ '{"say":"罵我笨？衝就衝","emotion":"生氣","actions":[{"op":"forward","cm":150}]}'
  │    └─ say 一產生完 → on_say → 遊戲視窗先顯示、先唸（動作還在路上）
  └─ parsing.parse_reply → 白名單驗證（失敗重試一次 → 仍失敗就發呆）
  │ session.apply
  ├─ quirks.limit_plan（記性差：只留前 max_plan 個動作）
  ├─ quirks.maybe_quirk（恍神：機率＝關卡設定；「停」「回充」不改）
  ├─ guardrail（護欄開啟且本關允許時）
  ├─ history（指令紀錄：畫面上對話框下方）
  └─ game.set_plan（展開成微步驟）
  │ session.tick × N
  ├─ game.step → 事件（cleaned / lego / smeared / ...）
  ├─ incidents.on_step → 突發事件
  └─ _absorb → 分數、受損、步數、失敗判定（爆炸／步數用完）、結算（三顆星）、成就、存檔
  │ 若被中斷 → pending_feedback → 再 think 一次（事件回饋閉環）
```

## 四層把關

| 層 | 位置 | 檢查什麼 | 為什麼 |
|---|---|---|---|
| 0. 結構化輸出（v9.2） | `llm/client.py`、`agent/parsing.py: REPLY_SCHEMA` | 請求帶回覆的 JSON Schema，伺服器在生成時就限制每一個字 | 格式錯誤從源頭消失；伺服器不支援就依序退回 `json_schema_lite`（去掉範圍）→ `json_object` → 純 Prompt，實際格式記在 log |
| 1. 白名單驗證 | `agent/parsing.py` | JSON 格式、動作名稱、參數範圍；`turn_*`／`suck` 可帶 `n`（展開成重複動作） | 模型輸出不可信；失敗自動重試一次，再失敗就「發呆」 |
| 2. 程式護欄 | `agent/guardrail.py` | 在複製的世界模擬計畫，會闖禁區就在前一步截斷 | 實測 7B 模型 67–83% 的計畫無視禁區；`Session(guardrail=True)` 或遊戲中 `/guard` 開啟 |
| 3. 遊戲規則 | `world/game.py`、`gameplay/` | 碰撞、受損、步數上限 | 世界本身的物理與勝負 |

第 0 層實測（2026-11-25，課程 JupyterHub）：三個課程模型都直接接受完整的 schema，沒有退回；
qwen2.5:7b 的格式正確率 94% → 100%，照做率和延遲不變。完整比較見 [evaluation_results.md](evaluation_results.md#5輸出格式純-prompt-vs-json_schemav922026-11-25)。

> 注意方向相反的設計：護欄是**程式幫 LLM 把關**（讓 Agent 更可靠）；恍神是**程式故意讓計畫出錯**（讓遊戲更難）。
> 兩者都在 `session.apply` 裡、LLM 之後、引擎之前，所以評估（`gameplay=False`）完全不受恍神影響。

另外，遊戲中的世界描述會附上【路線提示】（`agent/perception.py: route_hints`）：
BFS 算好「去最近那坨灰塵」的動作 JSON，因為實測 7B 模型規劃不出多段路線。v9.1 起世界描述列出的 5 坨灰塵每一坨都附路線和旁邊的家具（玩家說「去吸書櫃旁邊那坨」時照抄那一行）。評估時預設關閉；
v3 起第 6 關以後也關閉（`route_hints: False`，導航壞了要玩家指路），`vision` 限制世界描述只列 N 格內的灰塵。

## 執行緒安全

- `Session.lock`（RLock）保護 `game` 與玩法狀態；`Agent.think` 只在組 Prompt 時上鎖，呼叫 LLM 時不鎖
- 遊戲畫面用字串組 SVG（`render/board.py`），不需要 matplotlib，背景執行緒每個 tick 重畫也很快
- 遊戲視窗：背景執行緒每 `tick` 秒呼叫一次 `session.tick()`；按「停！」會把正在想的那句標記為 `discard`；widget 的值沒變就不送，減少前後端流量
- v10：模型回覆（或串流先到的 say）一到就叫醒背景迴圈（`threading.Event`），不用等下一個 tick；世界還是照固定節奏走
- v10：3D 世界狀態分成兩份。地圖、牆、家具放在 `.bd-static`（一關送一次，約 9 KB），會動的放在 `.bd-state`（每次重畫，約 0.4 KB）；
  兩份都帶 `skey`，前端對得上才合起來用
- v10 🧪 測試模式：`evaluation/testmode.TestRun` 每個模型一條執行緒同時跑；`llm.thread_model(name)` 讓「這條執行緒」用自己的模型，
  不會互相蓋掉 `STATE.model`；離線時每個模型有自己的 FakeLLM

## 遊戲視窗的前端（彈出視窗、鍵盤、🎤）

課程 JupyterHub（JupyterLab 4.6、ipywidgets 8）只有 widgets 擴充套件，沒有 jupyter-server-proxy／voila，
學生也不能裝擴充套件，所以不能另開網頁伺服器。做法：

1. 整個遊戲是一個 ipywidgets `VBox`（加上 `bendan-game` class）；Python 端照常用 widget 收發資料。
2. 一個 `HTML` widget 裡放 `<style>` 和一個 `<img src="data:," onerror=…>`：ipywidgets 的 HTML widget 不會過濾事件屬性，
   圖片載入失敗時就會執行我們的初始化 JS（實測在課程 JupyterHub 可行；不需要「信任」Notebook）。
3. 「🪟 彈出成獨立視窗」：`window.open()` 開一個同網域的空白視窗 → 複製 JupyterLab 的樣式表 →
   把遊戲的 DOM 節點搬過去。事件處理器和 widget 通訊都還在原本的頁面裡，所以照常運作；
   新視窗關閉（`pagehide`）時把節點搬回原位。結束遊戲時新視窗會自己關掉。
4. 鍵盤：在 capture 階段攔 Enter（`isComposing` 時不攔，避免中文輸入法選字時誤送），手動觸發 `change` 事件讓 widget 同步；
   Esc 觸發「停！」按鈕；↑／↓ 叫出歷史指令。
5. 🎤：Chrome `webkitSpeechRecognition`（`zh-TW`）。只有安全來源（https、localhost）能用；不能用時顯示替代方案，見 [voice_input.md](voice_input.md)。

## Log 與存檔

- `logs/game_log.jsonl`：每回合一行（指令、模型原話、驗證結果、事件、步數、受損、分數、延遲）
- `logs/eval_*.csv`、`logs/mood_eval_*.csv`：評估結果（心情實驗是 v1 的舊資料）
- `logs/test_runs/`：🧪 測試模式每一次的結果（JSON＋CSV），遊戲裡的「📂 紀錄」讀這裡
- `logs/difficulty_probe.csv`：難度曲線實測（`scripts/difficulty_probe.py`）
- log 每回合多記 `quirk`（這次恍神的種類）、`forgot`、`llm_actions`（被改之前 LLM 原本的計畫）
- `saves/progress.json`：星星、最佳分數、成就、累積事件數
- 兩者都在 `.gitignore`；位置可用環境變數 `BENDAN_LOG_DIR`、`BENDAN_SAVE_DIR` 改

## 測試

```bash
pytest -q          # 320+ 個測試，全部用離線 FakeLLM，不需要 API
```

涵蓋：每個關卡與 40 張隨機地圖可解、移動／碰撞／新障礙物、JSON 驗證、語氣與頂嘴、步數用完、每句話花步數、
突發事件、計分星級、成就、存檔解鎖、完整 Session 閉環、評估流程、渲染；v3：每種恍神、記性差、步數上限、停電、視野、導航關閉、會累、護欄停用、指令紀錄、SVG 兩種視角×每一關、方向標示、遊戲視窗。
v10：星級三條件、步數上限每關都過得了、測試模式（三個模型同時跑、存檔、CSV）、串流先講話、地圖只送一次。
