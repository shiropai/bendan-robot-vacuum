# 主畫面 3D 封面（X3 豪華版）移植到現在的 main

- 回覆：—
- 分支／PR：`engine/epic-cover`

## 做了什麼

封面原本在一個已經不存在的舊基底上開發，這次照現在的 main（含 🎤 持續聆聽）重新移植，不是合併。

- 新增 `bendan/ui/title3d.js`：主畫面的 3D 霓虹封面、角色插入（cut-in）、按「🎮 遊戲」的轉場。接在 `scene3d.js` 後面一起嵌進前端。
- `bendan/ui/widget_mode.py`：只加封面相關的部分（`CUTIN`、`cutin_html()`、`cover_html()`、`GAME_CSS` 主畫面／選單／轉場段、`TITLE3D_PATH`、`_js_code()`、按鈕的 `bd-cut-*` class、`bd-cover-live` 開關）；麥克風等 main 的功能都沒動。
- `bendan/ui/scene3d.js`：把笨笨的模型從 `make3d` 抽成最外層的 `makeBot(THREE, K, shadows)`，共用小工具（`canvasTex`、`M`、`mesh`、`mergeParts`、接觸陰影）抽成 `bot3dKit(THREE)`。模型內容照 main 原樣搬過去，遊戲裡的笨笨行為不變。
- 新增 `tests/test_title_cover.py`；`bendan/assets/COVER.md` 補上 3D 封面的說明（原本 cover.jpg 的段落保留）。

## 要對方注意的

`scene3d.js` 和 `widget_mode.py` 是 shiro 負責的畫面檔，這次改到了：**請 shiro 看一下 makeBot 的重構**（純搬移，沒改模型）。

測試：`pytest` 431 passed、8 skipped（main 是 399 passed、8 skipped；多的 32 個是封面測試）。
瀏覽器：headless chromium（swiftshader）實際跑過主畫面和遊戲 3D，沒有 console 錯誤；cut-in、轉場、離開主畫面釋放 WebGL、畫質「低」走靜態封面都正常。
環境連不到 cdn.jsdelivr.net，所以用 npm 的 three@0.160.0 代替 CDN 測。

## ❓ 待回答

無
