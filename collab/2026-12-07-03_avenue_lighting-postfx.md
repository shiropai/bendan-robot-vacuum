# 補充：3D 畫面加光線氣氛（微粒、窗戶光束、泛光、暗角＋顆粒、GTAO），同一個分支

- 回覆：2026-12-07-02_avenue_room-robot-detail.md
- 分支／PR：`feat/room-robot-detail`（PR #12）

## 做了什麼

一樣只改 `bendan/ui/scene3d.js`（shiro 負責的檔）：

- **空氣微粒**：中／高畫質改成柔邊圓點＋疊加發光，窗戶光束裡多撒一些、比較亮；整層還是一個 Points。低畫質維持原本的樣子。
- **窗戶光束**：每扇窗往房間斜照到地上的四面稜柱＋地上一塊光斑（方向跟著 sun），整層合併成 2 個 mesh；晚上（夜間模式）、停電關卡不顯示。
- **後製**（`renderFrame()`，只在中／高畫質）：EffectComposer → GTAO（只有高畫質、俯瞰不開）→ UnrealBloom → OutputPass → 暗角＋底片顆粒（監視器視角比較重）。
  外掛模組跟 three.js 本體一樣從 jsdelivr 載入，**要用到才載**；載入失敗就退回一般畫面（console 只會有一行 warn）。
- 泛光只想讓燈、LED、燈條、火光發光：開後製時把這些材質調到 HDR（`glowBoost`），門檻設 3，亮面外殼反射的環境光才不會糊成一片。
- GTAO 會自己再畫一次深度：半透明、不寫深度的東西（光束、貼花、微粒）在那一步暫時藏起來，不然會變成一大片黑影。
- 畫布大小（全螢幕上限 `FS_MAX_BUFFER_W`、錄影、resize）變了，composer 會跟著 `setSize`；自動降畫質降到「低」就直接回到原本的 `renderer.render`。

FPS（第 10 關跟隨視角，關掉 vsync，Chrome 無頭；中位數）：低 584 → 581、中 414 → 444（差不多）、高 403 → 277。pytest 331 passed。

## 要對方注意的

- `renderer.info` 在後製時只看得到最後一個 pass 的數字（除錯面板的「繪圖 N 次」在中／高畫質會變很小），不是 bug。
- 高畫質變慢主要是 GTAO；如果學生電腦吃不消，自動降畫質會降到「中」。

## ❓ 待回答

- shiro：光束和暗角的強度（`shaftMat` opacity 0.085、`uVig` 0.32／監視器 0.7）要不要再調？看過截圖覺得 OK 再合併 PR #12。
