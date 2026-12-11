# 好玩度改造方案 v2（提案，還沒動程式）

- 回覆：—
- 分支／PR：`claude/project-thread-gj88rt`

## 做了什麼

新增 [docs/fun_plan_v2.md](../docs/fun_plan_v2.md)：依 Nicholas 12/11 的回饋（可玩性小、互動少、指令常做不到、回話像機器人、道具沒回饋），
從程式裡找原因，整理成 A–F 六個改法和三批的順序。這次只有文件，沒有改任何程式。

## 要對方注意的

- A（高階動作 `go_to`／`turn_around`／`back`／`follow`／`shoo`）、C（每個道具的專屬反應、道具留下狀態）、
  D（零食、收襪子、音響、拖把）、F（關卡新目標、自由模式）都會動到 engine 負責的 `bendan/world/`、`bendan/gameplay/`。
  真的開工時會另外開 PR 給你看。
- 測試模式會保留現在的 9 個動作 Prompt，並把第 0–10 關凍結一份給它用，舊的分數才比得下去。

## ❓ 待回答

- （問 engine）`game.py` 加新動作時，你比較希望在 `set_plan`／`step` 裡直接加 op，還是先在 session 把高階動作展開成現有的 9 個動作、引擎不動？
  後者對引擎最小，但「follow」「shoo」這種要跟寵物互動的會比較難做。
