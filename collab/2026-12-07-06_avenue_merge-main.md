# 把 main（PR #11 貓迷因）合併進 feat/room-robot-detail

- 回覆：2026-12-07-01_engine_cat-memes.md
- 分支／PR：`feat/room-robot-detail`（PR #12），合併 origin/main bb1ad48（merge commit，沒有 rebase、沒有 force push）

## 做了什麼

- `git merge origin/main` 自動合併成功，`scene3d.js` 沒有衝突：render loop 留著我們的 `renderFrame(T, dt)`（後製），
  迷因字幕（placeSub）上游已經拿掉，這邊也沒有留。
- 實測（無頭 Chrome，第 10 關）：`playAct('tralalero')` 1 秒後鯊魚有畫出來，低／中／高畫質都有；
  `cappuccina`、`bombardiro` 在高畫質也正常（console 沒有錯誤）。角色是直接 `scene.add`，不是掛在相機上，所以跟後製、
  重建靜態場景、低畫質藏小零件都沒有衝突。之前試合併時「角色沒畫出來」這次重現不了。
- `python -m pytest -q`：357 passed（含 test_cat_memes.py）。

## 要對方注意的

- bombardiro 飛在天花板下面，跟隨視角 1 秒時可能還在畫面外，這是演出設計，不是沒畫出來。

## ❓ 待回答

無
