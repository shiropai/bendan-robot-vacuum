"""Session：完整 Agent 迴圈＋玩法系統＋非同步＋事件回饋＋Log。

```
玩家指令 ─► preprocess（語氣分析、禁區寫入記憶、「停」「回充」不經 LLM）
         ─► think（背景執行緒呼叫 LLM，畫面不卡住；語氣只影響笨笨怎麼回話）
         ─► apply（記性差→截斷、恍神→改計畫、護欄→攔禁區，再放進佇列取代舊計畫）
         ─► tick（每次走一步 → 突發事件 → 分數 → 失敗判定：只有「爆炸」和「步數用完」）
         ─► 計畫結束：寫 log、寫記憶；若被中斷 → 把事件回饋給 LLM 再回應一次（閉環）
         ─► 關卡結束：結算星級、檢查成就、存檔
```
每一回合寫成一行 JSON 到 `logs/game_log.jsonl`，評估模組會自動算指標；
同時記在 `session.history`（畫面上對話框下方的「指令紀錄」）。

`gameplay=False` 會關掉突發事件／恍神／計分（＝原始版本），評估時用來公平比較模型。
v10：拿掉心情、主人血壓、電量、連擊；笨笨不會再「拒絕」指令（罵它只會頂嘴）。
"""
import json
import random
import re
import threading
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from . import config, llm
from .world.units import fmt_len
from .agent import Agent, Memory, actions_to_text, guard_forbidden, update_rules_from_text
from .gameplay import IncidentDirector, Progress, Scoreboard, Temper, analyze_tone, check_achievements, stars_text
from .gameplay.mood import COMPLY, CONTRARY, IGNORE, TEMPER_EVENT, TEMPER_FLAG, contrary_actions
from .llm.fake import parse_simple_command
from .gameplay.quirks import limit_plan, maybe_quirk, quirk_chance
from .world import INTERRUPT_EVENTS, QUIET_EVENTS, E, Game
from .world.constants import MOVE_OPS


class JsonlLogger:
    def __init__(self, path=None):
        self.path = Path(path) if path else config.LOG_DIR / "game_log.jsonl"
        self._lock = threading.Lock()

    def write(self, record):
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


class NullLogger:
    path = Path("/dev/null")

    def write(self, record):
        pass


def pick_quote(quotes):
    """結算的「本關金句」：被罵之後的回嘴＞出包後的回應＞生氣／委屈＞得意＞其他；同一級挑最長的。"""
    def rank(q):
        if q.get("refused") or q.get("insulted"):
            return 4
        if q.get("kind") == "feedback":
            return 3
        return {"生氣": 2, "委屈": 2, "得意": 1}.get(q.get("emotion"), 0)
    if not quotes:
        return ""
    return max(quotes, key=lambda q: (rank(q), len(q["say"])))["say"]


STOP_RE = re.compile(r"\s*(停|停止|停下|停下來|煞車|別動|stop)[!！。.\s]*", re.I)
# 整句只是「回去充電」→ 跟「停」一樣直接處理（實測：模型常在 return_home 前自己加「前進 5 公尺」，撞牆就回不了家）
GO_HOME_RE = re.compile(r"\s*(請|麻煩|拜託)?\s*(你|笨笨)?\s*(快)?\s*(回到?充電座|回去充電座?|回充電座?|回充|回家|去充電)"
                        r"\s*(吧|啦|喔|了|好嗎|謝謝)?[!！。.~～\s]*")
# v6 連續移動：「往前」「前進」「直走」沒講距離 → 一直開到喊停。
# 實測 Qwen2.5-7B 賣蠢模式常把「往前」寫成 forward 1（只走一小格），Prompt 規定了也壓不住 → 由程式校正。
DRIVE_RE = re.compile(r"往前|向前|前進|直走|直直走|衝")
COUNT_RE = re.compile(r"([0-9]+|[一二兩三四五六七八九十幾半])\s*(格|步|公尺|米|公分|厘米|下|點)|一點|一下|一些|一小段|[0-9]+\s*(cm|m)\b")
EXECUTOR = ThreadPoolExecutor(max_workers=2)


def drive_fix(command, actions):
    """指令是「往前（沒講距離）」但計畫是 forward → 改成 drive；drive 之後的動作永遠輪不到，直接去掉。"""
    if not DRIVE_RE.search(command) or COUNT_RE.search(command) or not any(a["op"] == "forward" for a in actions):
        return actions
    out = []
    for a in actions:
        out.append({"op": "drive"} if a["op"] == "forward" else a)
        if out[-1]["op"] == "drive":
            break
    return out


class Session:
    def __init__(self, level_id=1, mode="silly", feedback_rounds=1, logger=None, progress=None, seed=None,
                 gameplay=True, guardrail=False):
        self.lock = threading.RLock()
        self.logger = logger or JsonlLogger()
        self.progress = progress if progress is not None else Progress()
        self.agent = Agent(mode, seed=seed, route_hints=gameplay, flavor=gameplay)
        self.feedback_rounds = feedback_rounds   # 事件回饋最多幾輪（0 = 不回饋）
        self.gameplay = gameplay
        self.guardrail = guardrail             # True＝程式攔截闖禁區的計畫（新手友善；關掉才看得到 LLM 闖禁區的笑點）
        self.seed = seed
        self.view = "3d"                      # v8：遊戲視窗只有 3D；文字模式用俯視 SVG
        self.game = None
        self.reset(level_id)

    @property
    def mode(self):
        return self.agent.mode

    def reset(self, level_id=None):
        with self.lock:
            lid = level_id if level_id is not None else self.game.level_id
            self.rng = random.Random(self.seed)
            self.game = Game(lid, seed=self.seed)
            cfg = self.game.cfg
            self.agent.memory = Memory()
            self.score = Scoreboard(gentle=not self.game.can_explode)
            specs = cfg.get("incidents", []) if self.gameplay else []
            self.director = IncidentDirector(specs, random.Random(self.rng.random()))
            self.event_counts, self.tone_counts = Counter(), Counter()
            self.id = uuid.uuid4().hex[:8]
            self.current = None
            self.pending_feedback = None
            self.n_commands = 0
            self.last_command = None
            self.last_tone = None
            self.temper = Temper()          # v10.1：罵它之後照不照做（程式決定；不顯示數字）
            self.temper_rng = random.Random(f"temper-{self.seed}") if self.seed is not None else random.Random()
            self.last_temper = COMPLY
            self.last_contrary = None       # 唱反調時程式先算好的 (動作, 說明)
            self.last_source = "text"       # "text"＝打字、"voice"＝語音（指令紀錄會標 🎤）
            self.result = None             # 關卡結算（結束後才有）
            self.new_achievements = []
            self.quotes = []               # 笨笨講過的話（結算時挑最好笑的）
            self.emotion = None
            self.history = []              # 指令紀錄（畫面上對話框下方）

    # ---------- 小工具 ----------
    @property
    def command_limit(self):
        return self.game.cfg.get("command_limit") if self.gameplay else None

    def commands_left(self):
        lim = self.command_limit
        return None if lim is None else max(lim - self.n_commands, 0)

    def busy(self):
        return bool(self.game.queue)

    @property
    def guard_allowed(self):
        """這關能不能開禁區護欄（進階關卡會停用）。"""
        return self.game.cfg.get("guardrail", True) is not False

    @property
    def guard_on(self):
        return self.guardrail and self.guard_allowed

    def quirk_chance(self):
        if not self.gameplay:
            return 0.0
        return quirk_chance(self.game.cfg, None, self.mode)

    def modifiers(self):
        """本關的難度標籤（畫面上顯示用）：[(圖示, 文字), ...]。"""
        cfg, g, out = self.game.cfg, self.game, []
        if not self.gameplay:
            return out
        if cfg.get("route_hints", True) is False:
            out.append(("🧭", "導航壞了：要你指路"))
        if cfg.get("quirks"):
            out.append(("🙃", f"恍神率 {self.quirk_chance():.0%}"))
        if cfg.get("max_plan"):
            out.append(("🧠", f"一次只記得 {cfg['max_plan']} 個動作"))
        if self.command_limit is not None:
            out.append(("💬", f"剩 {self.commands_left()} 句"))
        if g.step_limit:
            out.append(("⏱️", f"剩 {g.steps_left} 步"))
        if cfg.get("command_cost"):
            out.append(("🐢", f"每句話花 {cfg['command_cost']} 步"))
        if g.dark:
            out.append(("🌑", "停電：只看得到附近"))
        if cfg.get("vision"):
            out.append(("👓", f"笨笨只看得到 {fmt_len(cfg['vision'])} 內"))
        if not self.guard_allowed:
            out.append(("🛡️", "本關護欄停用"))
        elif self.guardrail:
            out.append(("🛡️", "護欄開啟"))
        if g.forbidden:
            out.append(("🚫", "禁區：" + "、".join(sorted(g.forbidden))))
        if g.need_home:
            out.append(("🏠", "最後要回充電座"))
        return out

    def _new_entry(self, command, kind, say="", actions=(), flags=(), voice=False):
        if voice:
            flags = ["🎤 語音", *flags]
        entry = {"no": self.n_commands, "cmd": command, "kind": kind, "say": say,
                 "tone": self.last_tone.describe() if (self.last_tone and kind == "command") else "",
                 "plan": actions_to_text(list(actions)) if actions is not None else "",
                 "flags": list(flags), "result": [], "done": False}
        self.history.append(entry)
        del self.history[:-50]
        return entry

    def _count_command(self):
        """多用一句指令；超過上限就失敗。回傳事件。"""
        lim = self.command_limit
        if lim is not None and self.n_commands >= lim:
            return self._absorb(self.game.fail("time_up", self.game.cfg.get("fail_text", "指令用完了，這關失敗。")))
        self.n_commands += 1
        return []

    # ---- 1) 玩家輸入的本地處理 ----
    def preprocess(self, command, source="text"):
        """回傳 {"handled": bool, "say": str, "events": [...], "refuse": False}。handled=True 代表不用問 LLM。

        v10：笨笨不會再拒絕指令，"refuse" 永遠是 False（留著是為了相容舊的呼叫端）。"""
        with self.lock:
            if self.game.over:
                return {"handled": True, "say": "這關已經結束囉！/reset 重來，或換下一關。", "events": [], "refuse": False}
            events = self._count_command()
            if self.game.over:
                return {"handled": True, "say": "……來不及了。", "events": events, "refuse": False}
            tone = analyze_tone(command, self.last_command)
            self.last_command, self.last_tone, self.last_source = command, tone, source
            if self.gameplay and tone.tags:           # 語氣只記下來（成就、紀錄用），不影響分數
                self.tone_counts.update(tone.tags)
                events += self._absorb([E("tone", f"🗣️ 語氣：{tone.describe()}", tags=tone.tags)])
            events += self._absorb([E("rule", n) for n in update_rules_from_text(self.game, command)])
            if self.game.over:
                return {"handled": True, "say": "……", "events": events, "refuse": False}
        if STOP_RE.fullmatch(command):            # 保底動作：「停」直接處理，不等 LLM
            return {"handled": True, "say": "收到！緊急煞車！", "events": events + self.stop(command, source=source),
                    "refuse": False}
        if GO_HOME_RE.fullmatch(command):         # 保底動作：「回充」也直接處理
            res = {"actions": [{"op": "return_home"}], "say": "好啦，回家充電。", "ok": True, "format_ok": True,
                   "raws": [], "latency": 0.0}
            return {"handled": True, "say": res["say"], "events": events + self.apply(command, res, kind="home"),
                    "refuse": False}
        with self.lock:
            events += self._command_cost()
            if self.game.over:
                return {"handled": True, "say": "……想太久了。", "events": events, "refuse": False}
            # v10.1：這句照不照做由程式先決定（「停」「回充」上面已經處理，永遠照做）
            self.last_temper = (self.temper.decide(tone, self.temper_rng, gentle=not self.game.can_explode)
                                if (self.gameplay and self.agent.mode == "silly") else COMPLY)
            # 唱反調：程式用規則解析主人要什麼、先算好反過來的動作（不靠模型：實測模型自己會先反一次）
            self.last_contrary = (contrary_actions(parse_simple_command(command), self.temper_rng)
                                  if self.last_temper == CONTRARY else None)
        return {"handled": False, "say": "", "events": events, "refuse": False}

    def _command_cost(self):
        """v10「一句話兩件事」：每句要問 LLM 的指令花掉 command_cost 步（「停」「回充」、回饋回合不算）。"""
        cost = self.game.cfg.get("command_cost") if self.gameplay else None
        g = self.game
        if not cost or g.over:
            return []
        g.steps += cost
        events = [E("slow", f"🐢 笨笨反應很慢，聽這句話花掉 {cost} 步。", cost=cost)]
        if g.step_limit and g.steps >= g.step_limit:
            events += g.fail("time_up", g.cfg.get("fail_text", "⏱️ 步數用完了，地板還沒掃完……"))
        return self._absorb(events)

    def stop(self, command="停", source="button"):
        with self.lock:
            self.game.queue.clear()
            ev = E("stopped", "收到「停」，動作佇列已清空。")
            if self.gameplay:
                self.event_counts["stopped"] += 1
            if self.current:
                self.current["events"].append(ev)
                self._finish()
            self.pending_feedback = None
            entry = self._new_entry(command, "stop", "收到！緊急煞車！", [], voice=source == "voice")
            entry.update(plan="（緊急煞車）", done=True)
            self._log({"kind": "local_stop", "command": command})
        return [ev]

    def local_plan(self, actions, label):
        """保底按鈕（例如「回充」）：不經 LLM 直接執行。回傳事件。"""
        with self.lock:
            if self.game.over:
                return []
            events = self._count_command()
            if self.game.over:
                return events
        res = {"actions": actions, "say": label, "ok": True, "format_ok": True, "raws": [], "latency": 0.0}
        return events + self.apply(label, res, kind="local")

    # ---- 2) 思考（在背景執行緒呼叫）----
    def think(self, command, feedback=None, refuse=False, on_say=None):
        """on_say：串流時 say 一出來就先呼叫（遊戲視窗用來「先講話再動」）。"""
        events = feedback["events"] if feedback else None
        # 語氣只在「玩家剛說的那一句」有用（回饋回合不帶）；正經模式、評估（gameplay=False）不帶
        fresh = self.gameplay and feedback is None and command == self.last_command
        tone = self.last_tone if fresh else None
        temper = self.last_temper if (fresh and self.last_temper != COMPLY) else None
        how = self.last_contrary[1] if (temper == CONTRARY and self.last_contrary) else ""
        res = self.agent.think(self.game, command, feedback_events=events, lock=self.lock, tone=tone,
                               refuse=refuse and feedback is None, on_say=on_say, temper=temper, temper_how=how)
        if temper:
            res["temper"] = temper
            if temper == CONTRARY and self.last_contrary:
                res["contrary_plan"] = self.last_contrary
        return res

    # ---- 3) 套用計畫 ----
    def apply(self, command, result, kind="command", depth=0):
        with self.lock:
            if self.game.over:
                return []
            temper = (result.get("temper") if (kind == "command" and not result.get("refused")
                                               and not result.get("dazed")) else None)
            if temper == IGNORE:
                return self._sulk(command, result)
            if self.current:
                self._finish(replaced=True)
            if result.get("emotion"):
                self.emotion = result["emotion"]
            if result.get("say") and kind not in ("local", "home"):      # 程式自動回的話不算「金句」
                insulted = kind == "command" and bool(self.last_tone and "罵人" in self.last_tone.tags)
                self.quotes.append({"say": result["say"], "emotion": result.get("emotion"), "command": command,
                                    "refused": bool(result.get("refused")), "insulted": insulted, "kind": kind})
            extra, flags = [], []
            if kind == "command" and not result.get("refused"):
                fixed = drive_fix(command, result.get("actions", []))
                if fixed != result.get("actions"):
                    result = dict(result, actions=fixed)
            llm_actions = result.get("actions", [])
            if temper == CONTRARY:                    # v10.1 唱反調：程式把主人要的動作反過來做
                acts, how = result.get("contrary_plan") or contrary_actions(llm_actions, self.temper_rng)
                result = dict(result, actions=acts, llm_actions=llm_actions, contrary=how)
                extra.append(E("contrary", TEMPER_EVENT[CONTRARY].format(how=how), how=how))
                flags.append(TEMPER_FLAG[CONTRARY])
            elif (self.gameplay and kind in ("command", "feedback")
                    and not result.get("refused") and not result.get("dazed")):
                acts, ev = limit_plan(llm_actions, self.game.cfg.get("max_plan"))      # 記性差
                if ev:
                    extra.append(ev)
                    flags.append("🧠 忘了後面")
                acts, ev = maybe_quirk(acts, self.game.cfg, self.rng, None, self.mode)  # 恍神
                if ev:
                    extra.append(ev)
                    flags.append("🙃 " + ev["name"])
                if acts is not llm_actions:
                    result = dict(result, actions=acts, llm_actions=llm_actions,
                                  quirk=ev["quirk"] if ev else None, forgot=any(e["type"] == "forgot" for e in extra))
            if (self.game.driving and kind in ("command", "feedback")
                    and not any(a["op"] in MOVE_OPS for a in result["actions"])):
                # v6 連續移動：開車中只說「左轉」「開吸塵」或聊天 → 做完繼續往前開（像開車打方向盤），要停得喊「停」
                result = dict(result, actions=list(result["actions"]) + [{"op": "drive"}], steered=True)
                flags.append("🚗 繼續開")
            if self.guard_on and kind != "local":
                safe, note = guard_forbidden(self.game, result["actions"])
                if note:
                    result = dict(result, actions=safe, guarded=True)
                    extra.append(E("guardrail", note))
                    flags.append("🛡️ 護欄攔下")
            self.game.set_plan(result["actions"])
            if result.get("refused"):
                flags.append("🙅 拒絕")
            if result.get("dazed"):
                flags.append("😵 當機")
            label = "（回報）" if kind == "feedback" else command
            voice = kind in ("command", "home") and self.last_source == "voice"
            entry = self._new_entry(label, kind, result.get("say", ""), result["actions"], flags, voice=voice)
            self.current = {"command": command, "kind": kind, "depth": depth, "result": result, "events": [],
                            "entry": entry}
            if result.get("refused"):
                extra.append(E("refused", "🙅 笨笨拒絕了這個指令！（試試說「請」、稱讚或道歉）"))
            if result.get("dazed"):
                extra.append(E("dazed", "😵 笨笨的腦袋當機，發呆中……"))
            out = self._absorb(extra)
            if self.current is not None and not self.game.queue:
                self._finish()
            return out

    def _sulk(self, command, result):
        """v10.1「假裝沒聽到」：不換計畫（原本在做的事繼續做），只講一句嘔氣的話。在 lock 裡呼叫。"""
        if result.get("emotion"):
            self.emotion = result["emotion"]
        say = result.get("say") or "哼。"
        self.quotes.append({"say": say, "emotion": result.get("emotion"), "command": command, "refused": True,
                            "insulted": bool(self.last_tone and "罵人" in self.last_tone.tags), "kind": "command"})
        ev = E("sulk", TEMPER_EVENT[IGNORE])
        entry = self._new_entry(command, "command", say, [], [TEMPER_FLAG[IGNORE]],
                                voice=self.last_source == "voice")
        entry.update(plan="（假裝沒聽到）", done=True, result=[{"type": ev["type"], "msg": ev["msg"]}])
        cur, self.current = self.current, None      # 事件不算在上一句指令頭上，上一句也不算被打斷
        out = self._absorb([ev])
        self.current = cur
        self._log({"kind": "sulk", "depth": 0, "command": command, "raw_outputs": result.get("raws", []),
                   "format_ok": result.get("format_ok"), "parse_ok": result.get("ok"), "say": say,
                   "llm_actions": result.get("actions", []), "actions": [], "emotion": result.get("emotion"),
                   "latency_s": round(result.get("latency", 0.0), 3), "temper": IGNORE, "events": ["sulk"]})
        self.agent.memory.remember_turn(f"{command}（你鬧脾氣假裝沒聽到）", [], [ev])
        return out

    # ---- 4) 每個 tick 執行一步 ----
    def tick(self):
        with self.lock:
            before = self.game.steps
            events = self.game.step()
            if self.gameplay and self.game.steps > before and not self.game.over:
                events += self.director.on_step(self.game)
            events = self._absorb(events)
            if self.current is not None and not self.game.queue:
                self._finish()
            return events

    def pop_feedback(self):
        with self.lock:
            fb, self.pending_feedback = self.pending_feedback, None
            return fb

    # ---- 玩法系統：處理事件 → 分數／結算（失敗判定在 Game：爆炸、步數用完）----
    def _absorb(self, events):
        derived = []
        if self.gameplay and events:
            self.event_counts.update(e["type"] for e in events)
            derived += self.score.on_events(events)
            self.event_counts.update(e["type"] for e in derived)
        out = list(events) + derived
        if self.current is not None:
            self.current["events"] += out
        if self.game.over and self.result is None:
            if self.current is not None:
                self._finish()
            out += self._conclude()
        return out

    def _conclude(self):
        g = self.game
        if not self.gameplay:
            self.result = {"cleared": g.cleared, "failed": g.failed, "n_commands": self.n_commands}
            return []
        res = self.score.finalize(g, self.n_commands, damaged=self.event_counts["damaged"])
        res["quote"] = pick_quote(self.quotes)
        stats = {"events": self.event_counts, "tones": self.tone_counts, "result": res, "level_id": g.level_id,
                 "total_dirt": g.total_dirt}
        totals = self.progress.totals + Counter(self.event_counts)
        new = check_achievements(stats, totals, self.progress.unlocked_achievements)
        self.progress.record(res, self.event_counts, new)
        self.result, self.new_achievements = res, new
        self._log({"kind": "level_end", "stars": res["stars"], "score": res["score"], "failed": g.failed,
                   "achievements": [a["id"] for a in new], "steps": g.steps, "damaged": res["damaged"]})
        title = "過關" if g.cleared else "失敗"
        events = [E("level_result", f"🏁 {title}！{stars_text(res['stars'])}  {res['score']} 分", result=res)]
        events += [E("achievement", f"🏅 解鎖成就「{a['icon']} {a['name']}」：{a['desc']}", id=a["id"]) for a in new]
        return events

    # ---- 5) 計畫結束：log＋記憶＋決定要不要回饋 ----
    def _finish(self, replaced=False):
        cur, self.current = self.current, None
        r, evs = cur["result"], cur["events"]
        types = [e["type"] for e in evs]
        interrupted = any(t in INTERRUPT_EVENTS for t in types)
        self._log({
            "kind": cur["kind"], "depth": cur["depth"], "command": cur["command"],
            "raw_outputs": r.get("raws", []), "format_ok": r.get("format_ok"), "retried": r.get("retried", False),
            "parse_ok": r.get("ok"), "dazed": r.get("dazed", False), "refused": r.get("refused", False),
            "errors": r.get("errors", [])[:5], "actions": r.get("actions", []), "say": r.get("say", ""),
            "emotion": r.get("emotion"), "latency_s": round(r.get("latency", 0.0), 3),
            "events": types, "interrupted": interrupted, "replaced": replaced,
            "forbidden_violation": "entered_forbidden" in types,
            "quirk": r.get("quirk"), "forgot": r.get("forgot", False), "llm_actions": r.get("llm_actions"),
            "flavor": r.get("flavor"), "temperature": r.get("temperature"), "format": r.get("format"),
            "temper": r.get("temper"), "contrary": r.get("contrary"),
        })
        entry = cur.get("entry")
        if entry is not None:
            shown = [e for e in evs if e["type"] not in QUIET_EVENTS | {"tone", "quirk", "forgot", "guardrail",
                                                                         "refused", "dazed"}]
            entry["result"] = [{"type": e["type"], "msg": e["msg"]} for e in shown[:4]]
            entry["interrupted"], entry["done"] = interrupted, True
        label = cur["command"] if cur["kind"] != "feedback" else f"（修正）{cur['command']}"
        self.agent.memory.remember_turn(label, r.get("actions", []), evs)
        if (not replaced and interrupted and cur["kind"] != "local"
                and cur["depth"] < self.feedback_rounds and not self.game.over):
            self.pending_feedback = {"command": cur["command"], "events": evs, "depth": cur["depth"] + 1}

    def _log(self, rec):
        g = self.game
        base = {"ts": datetime.now().isoformat(timespec="seconds"), "session": self.id, "level": g.level_id,
                "mode": self.agent.mode, "model": llm.model_name(), "gameplay": self.gameplay,
                "n_commands": self.n_commands, "level_cleared": g.cleared, "level_failed": g.failed,
                "dirt_left": len(g.dirt), "forbidden_rooms": sorted(g.forbidden), "violations_total": g.violations,
                "steps": g.steps, "damage": g.damage, "score": self.score.score}
        self.logger.write({**base, **rec})
