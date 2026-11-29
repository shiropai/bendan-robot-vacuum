"""Agent：組 Prompt → 呼叫 LLM → 解析驗證 →（失敗重試一次）→ 發呆演出。

`think()` 只回傳**結構化結果**，不直接動到遊戲世界。
"""
import random
import time
from contextlib import nullcontext

from .. import llm
from .flavor import level_flavor, pick_flavor
from .memory import Memory, events_to_text
from .parsing import REPLY_SCHEMA, early_say, parse_reply
from .perception import describe_world
from ..gameplay.mood import TEMPER_TEXT, tone_prompt
from .prompts import (ACTION_SPEC, FEEDBACK_TEXT, PERSONA_SERIOUS, PERSONA_SILLY, REFUSE_TEXT,
                      SILLY_STRENGTH)

DAZE_ACTIONS = [
    [],                                                                       # 原地發呆
    [{"op": "turn_left"}] * 4,                                                # 原地轉一圈
    [{"op": "turn_right"}, {"op": "turn_left"}, {"op": "turn_right"}, {"op": "turn_left"}],  # 原地亂扭
]


class Agent:
    def __init__(self, mode="silly", silliness=None, seed=None, route_hints=False, flavor=False):
        self.mode = mode              # "silly"＝賣蠢模式；"serious"＝正經模式（對照組）
        self.silliness = silliness    # None＝依關卡設定（再被心情修正）
        self.route_hints = route_hints  # True＝世界描述附上「去最近灰塵」的路線（遊戲中開啟，評估預設關閉）
        self.flavor = flavor          # True＝每句從提示詞池抽「今天的笨笨」（遊戲中開啟；評估、正經模式關閉）
        self.last_flavor = None
        self.memory = Memory()
        self.rng = random.Random(seed)
        # 有給 seed 才固定模型的抽樣（評估要可重現；平常玩 seed=None，每次都不一樣）。另開一個 rng，不影響上面那個的序列
        self.llm_rng = None if seed is None else random.Random(f"llm-{seed}")

    def effective_silliness(self, game, mood=None):
        base = game.cfg.get("silliness", 1) if self.silliness is None else self.silliness
        shift = mood.silliness_shift if mood is not None else 0
        return max(0, min(3, base + shift))

    def system_prompt(self, game, mood=None):
        if self.mode == "serious":
            persona = PERSONA_SERIOUS
        else:
            persona = PERSONA_SILLY + SILLY_STRENGTH[self.effective_silliness(game, mood)]
        return persona + "\n\n" + ACTION_SPEC

    def build_messages(self, game, command, feedback_events=None, mood=None, refuse=False, tone=None, temper=None,
                       temper_how=""):
        """tone（v10 遊戲用）：主人這一句的語氣 → 【主人的語氣】；mood（只剩評估的心情實驗用）→ 【你的心情】。

        temper（v10.1）：程式已經決定這句要鬧脾氣（"ignore"／"contrary"）→ 加【你的決定】，讓台詞對得上；
        temper_how：唱反調時程式會怎麼做（contrary_actions 的說明）。"""
        temper = temper if (temper in TEMPER_TEXT and self.mode == "silly" and feedback_events is None) else None
        hints = self.route_hints and game.cfg.get("route_hints", True)   # 進階關卡：導航壞了，要玩家指路
        world = describe_world(game, hints=hints, vision=game.cfg.get("vision"))
        mem = self.memory.to_text(game)
        mood_txt = (f"\n\n【你的心情】{mood.prompt_text(react=feedback_events is None)}"
                    if (mood is not None and self.mode == "silly") else "")
        if tone is not None and self.mode == "silly" and feedback_events is None and (ttxt := tone_prompt(tone, act_anyway=temper is None)):
            mood_txt += f"\n\n【主人的語氣】{ttxt}"
        self.last_flavor = None
        if self.flavor and self.mode == "silly":
            ftxt, self.last_flavor = pick_flavor(game, self.rng, mood)
            mood_txt += f"\n\n【今天的笨笨】\n{ftxt}"
        if feedback_events is None:
            user = f"【世界狀態】\n{world}\n\n【記憶】\n{mem}{mood_txt}\n\n【主人指令】\n{command}"
            if refuse:
                user = REFUSE_TEXT + "\n\n" + user
            elif temper:
                user = TEMPER_TEXT[temper].format(how=temper_how or "反著做") + "\n\n" + user
        else:
            user = (f"【執行結果】你剛剛為了主人的指令「{command}」執行動作，結果：{events_to_text(feedback_events)}\n\n"
                    f"【世界狀態】\n{world}\n\n【記憶】\n{mem}{mood_txt}\n\n" + FEEDBACK_TEXT)
        return [{"role": "system", "content": self.system_prompt(game, mood)}, {"role": "user", "content": user}]

    def think(self, game, command, feedback_events=None, lock=None, mood=None, refuse=False, tone=None, on_say=None,
              temper=None, temper_how=""):
        """on_say（v10）：模型的 say 一產生完就先呼叫 on_say(say)（串流；動作還在路上）。之後照常回傳整個結果。

        temper（v10.1）：只影響 Prompt；動作要怎麼改（不理你／唱反調）由 Session.apply 決定。"""
        with (lock or nullcontext()):          # 讀取世界狀態時上鎖（背景執行緒安全）
            messages = self.build_messages(game, command, feedback_events, mood, refuse, tone=tone, temper=temper,
                                           temper_how=temper_how)
        temperature = 0.2 if self.mode == "serious" else (level_flavor(game)["temperature"] if self.flavor else 0.8)
        result = {"command": command, "mode": self.mode, "raws": [], "errors": [],
                  "format_ok": False, "retried": False, "ok": False, "dazed": False,
                  "actions": [], "say": "", "emotion": None, "refused": False, "flavor": self.last_flavor,
                  "temperature": temperature, "format": None, "say_latency": None}
        t0 = time.perf_counter()

        def on_text(text):                      # 串流：say 完整了就先交出去（只交一次）
            if result["say_latency"] is None and (say := early_say(text)):
                result["say_latency"] = time.perf_counter() - t0
                try:
                    on_say(say)
                except Exception:               # noqa: BLE001 — 畫面那邊出錯不影響思考
                    pass
        call_seed = self.llm_rng.randrange(2 ** 31) if self.llm_rng else None
        for attempt in range(2):                # 解析失敗自動重試一次
            try:
                raw = llm.chat(messages, temperature=temperature, schema=REPLY_SCHEMA,
                               seed=None if call_seed is None else call_seed + attempt,
                               on_text=on_text if (on_say is not None and attempt == 0) else None)
                result["format"] = llm.STATE.last_format
            except Exception as exc:            # noqa: BLE001 — API 出錯就發呆，不讓遊戲當掉
                result["errors"].append(f"API 錯誤：{type(exc).__name__}: {str(exc)[:100]}")
                break
            result["raws"].append(raw)
            plan, errs = parse_reply(raw)
            if plan is not None:
                result.update(plan, ok=True, format_ok=(attempt == 0))
                break
            result["errors"] += errs
            if attempt == 0:
                result["retried"] = True
                messages = messages + [
                    {"role": "assistant", "content": raw},
                    {"role": "user", "content": "你的回覆不符合格式：" + "；".join(errs[:3])
                     + '。請只輸出一個 JSON 物件，例如 {"say": "好", "emotion": "普通", "actions": [{"op": "forward", "cm": 50}]}'},
                ]
        result["latency"] = time.perf_counter() - t0
        if not result["ok"]:                    # 兩次都失敗 → 發呆演出，把模型原話秀出來
            raw0 = result["raws"][-1].strip() if result["raws"] else ""
            result["actions"] = self.rng.choice(DAZE_ACTIONS)
            result["say"] = "（發呆中……）" + (f"我剛剛想說：「{raw0[:60]}」" if raw0 else "腦袋連不上線。")
            result["dazed"] = True
        if refuse:                              # 拒絕是「遊戲機制」決定的：模型就算照做也不算數
            result["actions"] = []
            result["refused"] = True
            result["say"] = result["say"] or "哼。"
        return result
