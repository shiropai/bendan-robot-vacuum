"""🎮 遊戲視窗（ipywidgets）：在 Notebook 執行一格，按「▶ 開啟遊戲視窗」就開一個全畫面的獨立遊戲視窗。

v10 版面（參考市面上的遊戲：3D 畫面佔滿整個視窗，其他東西用半透明的小元件疊在上面）：

    主畫面                                            遊戲中
    ┌──────────────────────────────────────┐          ┌──────────────────────────────────────────────┐
    │ 笨笨                                 │          │[⬅ 返回][第 3 關…]   [🛠️ 完好][👣][🧹][⚙️]│
    │ 掃地機     （封面圖）                │          │                                              │
    │                                      │          │              3D 畫面（佔滿）                 │
    │ (🎮 遊戲)                ┌ ⚙️ 設定 ┐ │          │                                              │
    │ (🧪 測試)                │選關、模型│ │          │     ┌──── 🤖 笨笨：最後一句話 ────┐         │
    │ (⚙️ 設定)                │畫質、聲音│ │          │     └─────────────────────────────┘         │
    │ (結束)                   └──────────┘ │          │     ( 跟笨笨說話…            🎤 ✋ )         │
    │                               v10.0  │          └──────────────────────────────────────────────┘
    └──────────────────────────────────────┘

- ⚙️ 選單（遊戲中右上角）：換視角、錄影、全螢幕、畫質、效能、聲音、回充、重來、📜 紀錄、成就／說明。
- 過關／失敗：正中間跳出結算卡片（再玩一次／下一關／回主畫面）。

技術說明：
- 遊戲迴圈與 LLM 都在背景執行緒，按「停！」可以隨時打斷。畫面是 ipywidgets（透過 Jupyter 的 comm 跟 Python 溝通）。
- 「遊戲視窗」是一小段前端 JS：把整個遊戲的 DOM 搬進 `window.open()` 開的新視窗（同一個網域，
  widget 的事件和通訊照常運作）；關掉視窗會自動搬回 Notebook。**不需要安裝任何 JupyterLab 擴充套件**。
  實測課程 JupyterHub（JupyterLab 4.6、ipywidgets 8）：只有 widgets 擴充套件、沒有 jupyter-server-proxy／voila，
  所以沒辦法另開一個網頁伺服器；這是不用裝東西就能做到「獨立遊戲視窗」的方法。視窗被擋時也可以按「在這裡玩」。
- 畫面上的 HTML 按鈕（data-act）透過一個隱藏的文字框把動作傳回 Python（`_on_act`），不用每個按鈕都做成 widget。
- 鍵盤：Enter 送出（中文輸入法選字時不會誤送）、Esc＝停！（選單開著時是關選單）、↑／↓ 叫出之前講過的指令。
  不在輸入框打字時：F＝全螢幕、H＝隱藏／顯示介面（只剩 3D 畫面，方便錄影）、N＝🌙 夜間（純畫面效果，不影響遊戲）。
  JS 介面在 `root.__bendanUI`（`hideUI(bool)`、`isUIHidden()`、`fullscreen()`、`isFullscreenLayout()`）。
- 下指令：課程 JupyterHub 是 http，瀏覽器不給麥克風，所以用**電腦內建聽寫**（Mac 按兩下 fn、Windows 按 Win+H）
  對著輸入列講話（見 `docs/voice_input.md`）。在自己電腦上（localhost）🎤 可以用：
  - 有 Whisper（`bendan.voice`）：**按住 🎤 講話、放開送出**（只點一下＝開始錄，再點一下結束）。
    瀏覽器錄 16 kHz WAV → 透過一個隱藏的 widget 交給 Python → Whisper 在背景執行緒轉文字 → 當成指令送出。
    用吼的（音量很大）會被當成「大吼」。
  - 沒有 Whisper：改用 Chrome 的 Web Speech API。
"""
import base64
import html
import functools
import json
import re
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import llm
from ..evaluation import testmode
from ..gameplay.memes import CatMemeTracker, pick_meme
from ..gameplay.progress import Progress
from ..gameplay.scoring import stars_text
from ..render import dialog_html, log_html, result_card_html, status_chips_html
from ..render.board import EMOTION_ICON, lid_color
from ..render.scene import scene_html, scene_static_html, static_key
from ..session import EXECUTOR, STOP_RE, Session
from ..world.constants import E
from ..world.levels import CAMPAIGN, level_title
from .commands import HELP, change_level, handle_slash

COVER = Path(__file__).resolve().parent.parent / "assets" / "cover.jpg"
LEVEL_CMD_RE = re.compile(r"^\s*/(levels?|next|unlock)\b", re.I)    # 遊戲中不能換關（要回主畫面選）
WIDGET_HELP = re.sub(r"<b>斜線指令</b>.*?<br>", "", HELP, count=1, flags=re.S)

VERSION = "v10.0"


def _tone_tags(s):
    """這一句指令的語氣標籤（罵人、道歉…）。v10 拿掉了心情（mood）系統，標籤改從 session.last_tone 拿；只有遊戲模式才算。"""
    if not getattr(s, "gameplay", False):
        return ()
    return tuple(getattr(getattr(s, "last_tone", None), "tags", None) or ())


def session_meme(s, thinking=False):
    """笨笨頭上要飄哪張迷因圖（id 或 None）。_render 會在 s.lock 裡面呼叫它，拿到一致的快照。

    語氣標籤（罵人…）只有遊戲模式才算（非遊戲模式不該用）。
    """
    g = s.game
    cur = getattr(s, "current", None)
    return pick_meme(emotion=getattr(s, "emotion", None), tags=_tone_tags(s),
                     thinking=bool(thinking), damaged=g.damage > 0, over=g.failed or "",
                     events=cur.get("events", ()) if cur else (), turn=getattr(s, "n_commands", 0))


def session_acts(s, tracker, thinking=False):
    """3D 演出（貓的迷因＋場景彩蛋）：把這一幀的狀態餵給 tracker，回傳要放進 scene_state 的 dict。
    跟 session_meme 一樣在 s.lock 裡面呼叫；語氣標籤只有遊戲模式才算。"""
    g = s.game
    cur = getattr(s, "current", None)
    return tracker.update(uid=g.uid, turn=getattr(s, "n_commands", 0), pos=g.pos,
                          tags=_tone_tags(s), emotion=getattr(s, "emotion", None),
                          events=cur.get("events", ()) if cur else (), over=g.failed or "", cleared=g.cleared,
                          roaches=sum(1 for o in g.objects.values() if o == "roach"), thinking=bool(thinking),
                          level=g.level_id)


# 主畫面選單的角色插入（cut-in）：按鈕代號（Python 替按鈕加 class bd-cut-<代號>）、笨笨的表情（scene3d.js 的 drawFace）、台詞
CUTIN = (
    ("play", "cool", "出發！今天也要把地板掃乾淨……大概。"),
    ("test", "scared", "考試？我、我有準備喔！"),
    ("settings", "think", "要幫我換腦袋嗎？會痛嗎？"),
    ("quit", "sad", "你要走了嗎……我會乖乖待在充電座等你。"),
)


def cutin_html():
    """選單按鈕被指到時從右邊甩進來的紅黑面板（開關、換台詞由 title3d.js 處理）。

    「窗」（.bd-cutin-shot）在有 3D 封面時是透明的，title3d.js 用同一個 renderer 在那一塊畫笨笨的特寫；
    沒有 3D（畫質低、退回靜態封面）時窗裡是 CSS 畫的笨笨，表情跟著 data-face 換。
    """
    lines = "".join(f"<div class='bd-cutin-line' data-who='{who}' data-face='{face}'><span>{html.escape(text)}</span></div>"
                    for who, face, text in CUTIN)
    return ("<div class='bd-cutin' aria-hidden='true'><div class='bd-cutin-band'></div>"
            "<div class='bd-cutin-shot'><div class='bd-cutin-bot'><i></i><i></i></div></div>"
            f"{lines}</div>")


def cover_html():
    """主畫面的封面（X3 豪華版）：3D 封面畫布（title3d.js）＋ Persona 風的斜切大標題＋角色插入面板，右下角是版本號。

    封面插畫 cover.jpg 一直墊在最底下：3D 第一張畫好才把畫布淡入；畫質「低」、畫質「自動」但這台電腦畫得太慢、
    不支援 WebGL、CDN 載不到、或系統設定「減少動態效果」時畫布保持透明，看到的就是這張靜態封面。沒有圖檔時用漸層背景。
    """
    if COVER.exists():
        bg = f"url(data:image/jpeg;base64,{base64.b64encode(COVER.read_bytes()).decode()})"
    else:
        bg = "linear-gradient(135deg,#0f4c5c,#e36414)"
    return (f"<div class='bd-cover' style=\"background-image:{bg}\">"
            "<div class='bd-cover-3d'></div><div class='bd-cover-shade'></div>"
            "<div class='bd-cover-title'><div class='bd-cover-sub'>笨笨</div>"
            "<div class='bd-cover-main'>掃地機</div>"
            "<div class='bd-cover-tag'>用嘴巴指揮掃地機器人：它會聽話……大概吧！</div></div>"
            f"{cutin_html()}<div class='bd-version'>{VERSION}</div></div>")


LAUNCH_HTML = (
    "<div class='bd-launchcard'><div class='bd-launch-icon'>🧹</div><div class='bd-launch-body'>"
    "<div class='bd-launch-title'>笨笨掃地機</div>"
    "<div class='bd-launch-sub'>遊戲開在獨立的全畫面視窗裡。按了沒反應的話，點網址列右邊的「已封鎖彈出式視窗」圖示 → 一律允許，再按一次。</div>"
    "<div class='bd-launch-btns'><button class='bd-launchbtn' data-act='popout'>▶ 開啟遊戲視窗</button>"
    "<button class='bd-linkbtn' data-act='inline'>在這裡玩</button></div></div></div>")

MENU_ITEMS = (
    ("cam", "🎥 換視角", "跟隨 → 笨笨視角 → 俯瞰 → 監視器"),
    ("rec", "<span class='bd-rec-off'>🎬 錄影</span><span class='bd-rec-on'>⏹ 停止錄影</span>",
     "把 3D 畫面（含字幕和音效）錄成影片檔；錄影時每 5 秒自動換機位"),
    ("fullscreen", "⛶ 全螢幕", "再按一次（或 Esc）離開全螢幕"),
    ("rec-lock", "🔒 錄影鎖定機位", "切換錄影時要不要鎖定目前視角（預設每 5 秒自動換機位）", "bd-lockbtn"),
    ("night", "🌙 夜間", "夜間燈光，純畫面效果、不影響遊戲（鍵盤 N）"),
    ("hideui", "🙈 隱藏介面", "只留 3D 畫面，方便錄影（鍵盤 H 再叫回來）"),
    ("quality", "⚙️ 畫質", "自動 → 低（最省）→ 中 → 高（最漂亮）"),
    ("stats", "📈 效能", "顯示 FPS、每張畫面的繪圖次數"),
    ("tts", "🔊 聲音開／關", "笨笨說話和音效"),
    ("home", "🔋 回充電座", "直接回充電座（可以修好一級受損）"),
    ("reset", "↺ 重來", "重玩這一關"),
    ("log", "📜 紀錄", "最近的事件和指令紀錄"),
    ("info", "📋 成就／說明", "成就和指令說明"),
    ("popout", "🪟 開成獨立視窗", "", "bd-hide-popped"),
    ("dock", "⤓ 拉回 Notebook", "", "bd-only-popped"),
)


def menu_html(tts=True):
    """遊戲中右上角的 ⚙️ 選單（開關由前端處理，內容幾乎不會變，不會每個 tick 重畫）。"""
    items = []
    for item in MENU_ITEMS:
        act, label, tip = item[:3]
        cls = (" " + item[3]) if len(item) > 3 else ""
        if act == "rec":
            cls += " bd-recbtn"
        if act == "tts":
            label = "🔊 聲音：開" if tts else "🔇 聲音：關"
        items.append(f"<button class='bd-mi{cls}' data-act='{act}' title='{html.escape(tip, quote=True)}'>{label}</button>")
    return ("<div class='bd-menu'><button class='bd-chip bd-chipbtn bd-menubtn' data-act='menu' title='選單'>⚙️</button>"
            f"<div class='bd-menulist'>{''.join(items)}</div></div>")


QUALITY_HTML = (
    "<div class='bd-setrow'><span class='bd-setlabel'>🖥️ 畫質</span>"
    + "".join(f"<button class='bd-seg' data-act='quality-set' data-q='{k}' title='{t}'>{n}</button>"
              for k, n, t in (("auto", "自動", "預設：依電腦速度自動調整（卡了就降一級）"), ("low", "低", "不要陰影，最省電"),
                              ("mid", "中", "一般"), ("high", "高", "最漂亮，需要好一點的顯示卡")))
    + "</div>")


_ACTIVE_UI = None
STT_EXECUTOR = ThreadPoolExecutor(max_workers=1)     # 語音辨識另外一條執行緒，不跟 LLM 搶
TTS_EXECUTOR = ThreadPoolExecutor(max_workers=2)     # 音檔 TTS 合成另外開池，不卡背景迴圈與 LLM

# 3D 用的 Three.js（鎖定版本、ESM；第一次切到 3D 時才下載，約 750 KB）。3D 場景的程式在 scene3d.js
THREE_BASE = "https://cdn.jsdelivr.net/npm/three@0.160.0"
SCENE3D_JS = (Path(__file__).with_name("scene3d.js")).read_text(encoding="utf-8")
# 主畫面的 3D 封面（笨笨用 scene3d.js 的 makeBot，所以要接在 scene3d.js 後面）
TITLE3D_PATH = Path(__file__).with_name("title3d.js")
TITLE3D_JS = TITLE3D_PATH.read_text(encoding="utf-8")

MIC_HELP = (
    "🎤 <b>瀏覽器不給麥克風權限</b>：課程 JupyterHub 是 http（不是 https），Chrome 只在安全連線開放麥克風。<br>"
    "✅ <b>現在就能用的方法：電腦內建聽寫</b>——Mac 按兩下 <kbd>fn</kbd>（或 🌐 鍵）、Windows 按 <kbd>Win</kbd>+<kbd>H</kbd>，"
    "對著輸入框直接講中文，講完按 Enter。<br>"
    "⚙️ 想讓 🎤 按鈕直接能用：請助教幫 JupyterHub 加上 https；或只在自己的電腦上，到 Chrome 的 "
    "<code>chrome://flags/#unsafely-treat-insecure-origin-as-secure</code> 加入這個網址後重開瀏覽器。"
    " <button class='bd-btn' data-act='close-toast'>知道了</button>")

GAME_CSS = """
.bendan-game{position:relative;max-width:1200px;box-sizing:border-box;color:#222;
  font-family:-apple-system,'PingFang TC','Noto Sans TC','Microsoft JhengHei',sans-serif}
.bendan-game *{box-sizing:border-box}
/* ---------- Notebook 裡的啟動卡片（遊戲開在獨立視窗；被擋時可以「在這裡玩」） ---------- */
.bd-launchcard{display:flex;align-items:center;gap:18px;padding:16px 20px;border-radius:18px;color:#fff;
  background:linear-gradient(120deg,#14213d,#1f4e79);box-shadow:0 6px 18px rgba(0,0,0,.18)}
.bd-launch-icon{font-size:54px;line-height:1}
.bd-launch-title{font-size:24px;font-weight:900;letter-spacing:1px}
.bd-launch-sub{font-size:13px;opacity:.85;margin:4px 0 10px;line-height:1.5}
.bd-launch-btns{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.bd-launchbtn{font-size:18px;font-weight:900;padding:10px 26px;border-radius:999px;border:3px solid #fff;cursor:pointer;color:#fff;
  background:linear-gradient(180deg,#7ed957,#3fa535);box-shadow:inset 0 -5px 0 rgba(0,0,0,.18),0 4px 10px rgba(0,0,0,.3)}
.bd-launchbtn:hover{filter:brightness(1.08)}
.bd-linkbtn{background:none;border:none;color:#cfe3ff;text-decoration:underline;cursor:pointer;font-size:14px}
.bendan-popped .bd-launch,.bd-inline .bd-launch{display:none!important}
.bd-placeholder{padding:14px;border:2px dashed #94b8e0;border-radius:12px;background:#f3f8ff;font-size:15px;color:#222}
/* ---------- 舞台：主畫面和遊戲畫面都疊在這裡 ---------- */
.bendan-stage{position:relative!important;width:100%!important;aspect-ratio:16/9;min-height:380px;overflow:hidden!important;
  border-radius:14px;background:#0f1d2b;margin:0!important;container-type:size}
.bendan-game:not(.bendan-popped):not(.bd-inline) .bendan-stage{display:none!important}
.bendan-game.bendan-popped{max-width:none;width:100vw;height:100vh;margin:0;padding:0}
.bendan-popped .bendan-stage,.bendan-game:fullscreen .bendan-stage{width:100vw!important;height:100vh!important;aspect-ratio:auto;
  border-radius:0;min-height:0}
.bendan-game:fullscreen{max-width:none;background:#0f1d2b}
body.bendan-popup-body{margin:0;overflow:hidden!important;background:#0f1d2b!important;position:static!important}
.bd-titlescreen,.bd-gamescreen{position:absolute!important;inset:0;margin:0!important;width:auto!important;height:auto!important}
/* ---------- 主畫面（X3 豪華版）：3D 霓虹封面（title3d.js）＋ Persona 風的紅黑斜切選單 ---------- */
.bd-coverbox{position:absolute!important;inset:0;margin:0!important;width:100%!important;height:100%!important}
.bd-coverbox>div,.bd-cover{width:100%;height:100%}
.bd-cover{position:relative;overflow:hidden;background-color:#04070d;background-size:cover;background-position:center}
.bd-cover-3d{position:absolute;inset:0;opacity:0;transition:opacity .9s ease}
.bd-cover-3d canvas,.bd-go-cam canvas{width:100%!important;height:100%!important;display:block}
.bd-cover-3d-on .bd-cover-3d{opacity:1}
.bd-cover-shade{position:absolute;inset:0;pointer-events:none;
  background:linear-gradient(90deg,rgba(0,0,0,.7) 0%,rgba(0,0,0,.25) 38%,rgba(0,0,0,0) 60%)}
.bd-cover-title{position:absolute;left:4.5%;top:6%;line-height:1;transform:rotate(-5deg);transform-origin:left top;
  animation:bdTitleIn .6s cubic-bezier(.2,1.5,.4,1) backwards}
.bd-cover-sub{display:inline-block;padding:.08em .4em .12em;font-size:max(22px,min(4.6cqw,8cqh));font-weight:900;color:#fff;letter-spacing:6px;
  background:#e60012;transform:skewX(-14deg);box-shadow:max(4px,.5cqw) max(4px,.5cqw) 0 #0b0b0b}
.bd-cover-main{position:relative;isolation:isolate;width:max-content;margin:-.04em 0 0 .3em;padding:0 .2em .04em .12em;
  font-size:max(46px,min(11cqw,19cqh));font-weight:900;font-style:italic;letter-spacing:2px;color:#fff;
  -webkit-text-stroke:max(1px,.18cqw) #0b0b0b;paint-order:stroke fill;
  text-shadow:0 0 .05em #22e5ff,0 0 .18em rgba(34,229,255,.85),0 0 .45em rgba(34,229,255,.5)}
.bd-cover-main::before{content:'';position:absolute;inset:.1em -.04em .02em;z-index:-1;background:#0b0b0b;transform:skewX(-14deg);
  box-shadow:.09em .07em 0 #e60012}
.bd-cover-tag{display:inline-block;margin:1cqw 0 0 1.6cqw;padding:.3em .8em;font-size:max(12px,min(1.45cqw,2.6cqh));font-weight:800;color:#0b0b0b;
  background:#fff;transform:skewX(-14deg);box-shadow:max(3px,.35cqw) max(3px,.35cqw) 0 #e60012}
.bd-version{position:absolute;right:1.6%;bottom:2%;font-size:12px;font-weight:700;color:rgba(255,255,255,.85);text-shadow:0 1px 3px #000}
.bd-menucol{position:absolute!important;left:5%;top:47%;width:min(320px,29%)!important;margin:0!important;z-index:3;gap:max(12px,2.4cqh);
  overflow:visible!important}
.bd-pill{width:100%!important;height:auto!important;margin:0!important;padding:max(8px,1.6cqh) 0 max(8px,1.6cqh) 1.3em!important;
  border:0!important;border-radius:0!important;text-align:left!important;cursor:pointer;
  font-size:max(16px,2.3cqw)!important;font-weight:900!important;font-style:italic;color:#fff!important;letter-spacing:3px;line-height:1.2!important;
  background:linear-gradient(105deg,#e60012 0 9%,#0b0b0b 9% 100%)!important;box-shadow:max(4px,.45cqw) max(4px,.45cqw) 0 #e60012!important;
  transform:skewX(-14deg);transform-origin:left center;
  transition:transform .16s cubic-bezier(.3,1.7,.5,1),color .08s,box-shadow .08s;
  animation:bdSlamIn .5s cubic-bezier(.2,1.4,.4,1) backwards}
.bd-menucol>.bd-pill:nth-child(2){animation-delay:.07s}
.bd-menucol>.bd-pill:nth-child(3){animation-delay:.14s}
.bd-menucol>.bd-pill:nth-child(4){animation-delay:.21s}
.bd-pill-main{background:linear-gradient(105deg,#0b0b0b 0 9%,#e60012 9% 100%)!important;box-shadow:max(4px,.45cqw) max(4px,.45cqw) 0 #0b0b0b!important}
.bd-pill:hover,.bd-pill.mod-active{transform:translateX(.35em) scale(1.08) rotate(-3deg) skewX(-14deg);color:#e60012!important;
  background:linear-gradient(105deg,#e60012 0 9%,#fff 9% 100%)!important;box-shadow:max(5px,.6cqw) max(5px,.6cqw) 0 #0b0b0b!important}
.bd-pill:active{animation:bdSlamIn .5s cubic-bezier(.2,1.4,.4,1) backwards,bdImpact .22s ease-out;filter:brightness(1.2)}
@keyframes bdSlamIn{0%{opacity:0;transform:translateX(-130%) skewX(-30deg)}65%{opacity:1;transform:translateX(5%) skewX(-8deg)}
  100%{transform:skewX(-14deg)}}
@keyframes bdImpact{0%{transform:translateX(.2em) scale(.9) skewX(-14deg)}
  45%{transform:translateX(.55em) scale(1.13) rotate(-5deg) skewX(-18deg);box-shadow:0 0 0 max(3px,.4cqw) #fff,max(8px,.9cqw) max(8px,.9cqw) 0 #0b0b0b}
  100%{transform:translateX(.35em) scale(1.08) rotate(-3deg) skewX(-14deg)}}
@keyframes bdTitleIn{0%{opacity:0;transform:translateX(-40%) rotate(-12deg) scale(1.3)}70%{opacity:1;transform:translateX(2%) rotate(-4deg) scale(.98)}
  100%{transform:rotate(-5deg)}}
/* ---------- 角色插入（cut-in）：選單按鈕被指到時右邊甩進紅黑面板；有 3D 時「窗」是透明的，title3d.js 在那一塊畫笨笨特寫 ---------- */
.bd-cutin{position:absolute;right:0;top:9%;width:44%;height:70%;z-index:2;pointer-events:none;
  transform:translateX(115%);visibility:hidden;transition:transform .2s cubic-bezier(.5,0,.9,.5),visibility 0s .2s}
.bd-cutin.on{transform:none;visibility:visible;transition:transform .32s cubic-bezier(.2,1.35,.4,1),visibility 0s}
.bd-cutin-band{position:absolute;left:5%;width:18%;top:6%;bottom:14%;background:#e60012;transform:skewX(-12deg);
  box-shadow:calc(-1 * max(6px,1cqw)) max(6px,1cqw) 0 #0b0b0b}
.bd-cutin-shot{position:absolute;left:16%;right:4%;top:0;bottom:31%;overflow:hidden;border:max(4px,.5cqw) solid #0b0b0b;
  background:radial-gradient(circle at 50% 62%,#5a0010,#0b0b0b 72%);
  box-shadow:max(6px,.8cqw) max(6px,.8cqw) 0 #e60012,max(9px,1.2cqw) max(9px,1.2cqw) 0 #fff}
.bd-cutin-shot::before{content:'';position:absolute;left:-22%;top:-5%;bottom:-5%;width:30%;background:#0b0b0b;transform:skewX(-14deg);z-index:1}
.bd-cutin-3d.on .bd-cutin-shot{background:transparent}
.bd-cutin-3d .bd-cutin-bot{display:none}
.bd-cutin-bot{position:absolute;left:54%;top:58%;width:52%;aspect-ratio:1;transform:translate(-50%,-50%) scaleY(.62);border-radius:50%;
  background:radial-gradient(circle,#98c1d9 0 58%,#22e5ff 59% 61%,#24282f 62%);box-shadow:0 0 2cqw rgba(34,229,255,.55)}
.bd-cutin-bot::before{content:'';position:absolute;left:27%;right:27%;top:35%;height:30%;border-radius:12%;background:#0b1220}
.bd-cutin-bot i{position:absolute;top:41%;width:8%;height:17%;border-radius:30%;background:#5ef2ff;transition:all .15s}
.bd-cutin-bot i:first-child{left:36%}
.bd-cutin-bot i:last-child{right:36%}
.bd-cutin[data-face=cool] .bd-cutin-bot i{top:45%;width:13%;height:7%;border-radius:2px}
.bd-cutin[data-face=scared] .bd-cutin-bot i{top:39%;width:11%;height:21%;border-radius:50%;box-shadow:inset 0 0 0 max(2px,.35cqw) #5ef2ff,inset 0 0 0 9cqw #0b1220}
.bd-cutin[data-face=think] .bd-cutin-bot i{top:47%;width:5%;height:8%;border-radius:50%}
.bd-cutin[data-face=sad] .bd-cutin-bot i{top:47%;height:10%;border-radius:0 0 50% 50%}
.bd-cutin-line{position:absolute;left:2%;right:8%;bottom:5%;padding:.55em .9em;font-size:max(14px,min(1.9cqw,3.4cqh));font-weight:900;
  line-height:1.35;color:#fff;background:#0b0b0b;transform:skewX(-12deg);box-shadow:max(4px,.5cqw) max(4px,.5cqw) 0 #fff;
  opacity:0;transition:opacity .15s}
.bd-cutin-line>span{display:inline-block;transform:skewX(12deg)}
.bd-cutin-line.on{opacity:1;animation:bdCutLine .3s cubic-bezier(.2,1.4,.4,1)}
@keyframes bdCutLine{0%{opacity:0;transform:translateX(16%) skewX(-26deg)}100%{opacity:1;transform:skewX(-12deg)}}
/* ---------- 按「🎮 遊戲」的轉場：title3d.js 疊在舞台最上層的純視覺覆蓋層（Python 照常切畫面，覆蓋層的動畫跑完才拿掉） ---------- */
.bd-go{position:absolute;inset:0;z-index:50;pointer-events:none;overflow:hidden;animation:bdGoOut 1.2s linear forwards}
.bd-go>div{position:absolute;pointer-events:none}
.bd-go-bg{inset:0;background:repeating-linear-gradient(115deg,#0b0b0b 0 7%,#2a0006 7% 8%)}
.bd-go-cam{inset:0}
.bd-go-slash{left:-25%;right:-25%;top:40%;height:20%;background:#e60012;transform-origin:left center;transform:rotate(-14deg) scaleX(0);
  box-shadow:0 max(8px,1.2cqw) 0 #0b0b0b,0 calc(-1 * max(8px,1.2cqw)) 0 #fff;animation:bdGoSlash .55s .06s cubic-bezier(.7,0,.2,1) forwards}
.bd-go-flash{inset:0;background:#ff1f3d;animation:bdGoFlash .4s ease-out forwards}
.bd-go .bd-go-shard{position:absolute!important;margin:0!important;pointer-events:none;
  animation:bdGoShardA .75s cubic-bezier(.4,0,.9,.6) calc(var(--i) * 35ms) forwards!important}
.bd-go .bd-go-shard-a{clip-path:polygon(0 0,58% 0,44% 100%,0 100%)}
.bd-go .bd-go-shard-b{clip-path:polygon(58% 0,100% 0,100% 100%,44% 100%);animation-name:bdGoShardB!important}
@keyframes bdGoOut{0%,82%{opacity:1}100%{opacity:0}}
@keyframes bdGoFlash{0%{opacity:1}100%{opacity:0}}
@keyframes bdGoSlash{0%{transform:rotate(-14deg) scaleX(0)}55%{transform:rotate(-14deg) scaleX(1)}
  100%{transform:rotate(-14deg) translateX(130%) scaleX(1)}}
@keyframes bdGoShardA{0%{transform:skewX(-14deg)}
  100%{transform:translate(-55cqw,calc(var(--i) * -12cqh + 8cqh)) rotate(-48deg) skewX(-14deg);opacity:0}}
@keyframes bdGoShardB{0%{transform:skewX(-14deg)}
  100%{transform:translate(95cqw,calc(var(--i) * 14cqh - 30cqh)) rotate(36deg) skewX(-14deg);opacity:0}}
@media (prefers-reduced-motion: reduce){
  .bd-pill,.bd-pill:active,.bd-cover-title,.bd-cutin-line.on{animation:none!important}
  .bd-pill,.bd-cover-3d{transition:none!important}
  .bd-cutin,.bd-cutin.on{transform:none;opacity:0;transition:opacity .25s,visibility 0s .25s}   /* 角色插入不甩進來，只淡入淡出 */
  .bd-cutin.on{opacity:1;transition:opacity .25s,visibility 0s}}
.bd-panel{position:absolute!important;right:4%;top:6%;bottom:6%;width:min(560px,54%)!important;margin:0!important;z-index:4;
  overflow-y:auto!important;overflow-x:hidden!important;box-sizing:border-box;background:rgba(255,255,255,.97);border-radius:18px;padding:14px 18px!important;
  box-shadow:0 10px 30px rgba(0,0,0,.4);gap:8px;color:#222}
.bd-panel>*{flex-shrink:0!important;max-width:100%;box-sizing:border-box}   /* 內容比面板高時用捲的，不要把按鈕列擠成 0 高 */
.bd-panel h3{margin:0 0 4px;font-size:20px}
.bd-panel .widget-dropdown select{font-size:15px;height:36px;border-radius:10px}
.bd-setrow{display:flex;align-items:center;gap:6px;flex-wrap:wrap;font-size:14px}
.bd-setlabel{font-weight:800;min-width:78px}
.bd-seg{font-size:14px;padding:6px 14px;border-radius:999px;border:2px solid #ddd;background:#fff;cursor:pointer;color:#222}
.bd-seg.on{background:#ffb703;border-color:#c98a00;font-weight:800}
.bd-li{background:#fff8e6;border-radius:12px;padding:8px 12px;font-size:14px;line-height:1.5;color:#333}
.bd-modelpick button{font-weight:bold;border-radius:999px!important;margin-right:4px!important}
.bd-modelpick button.mod-active{background:#ffb703!important;box-shadow:inset 0 0 0 2px #c98a00!important}
.bd-ttsbtn{border-radius:999px!important;font-weight:bold!important}
.bd-ttsbtn.mod-active{background:#ffb703!important;border-color:#c98a00!important;box-shadow:inset 0 0 0 2px #c98a00!important;color:#222!important}
.bd-muted{color:#888;font-size:13px}
/* 跑分表 */
.bd-bench h3{margin:6px 0}
.bd-bench table{border-collapse:collapse;width:100%;font-size:13px;margin:4px 0}
.bd-bench th,.bd-bench td{border-bottom:1px solid #eee;padding:5px 8px;text-align:center;vertical-align:top}
.bd-bench tr>th:first-child{text-align:left;white-space:nowrap}
.bd-bench .bd-tip{font-size:11px;color:#888;font-weight:normal;white-space:normal}
.bd-bench .bd-bar{height:6px;background:#ff9f1c;border-radius:3px;margin-top:4px}
.bd-bench .bd-best{background:#e7f7ea;font-weight:bold}
.bd-benchmeta{font-size:12px;color:#666;margin:2px 0}
/* 🧪 測試模式 */
.bd-panel-wide{width:min(780px,66%)!important}
.bd-testctl{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.bd-testctl .widget-dropdown{width:auto!important;flex:1 1 220px}
.bd-testbtn{border-radius:999px!important;font-weight:800!important;height:36px!important}
.bd-test{display:flex;flex-direction:column;gap:8px;color:#222}
.bd-t-head{font-weight:800;font-size:15px}
.bd-t-model{background:#f6f7f9;border-radius:12px;padding:8px 12px}
.bd-t-name{display:flex;align-items:center;gap:6px;font-weight:800;font-size:14px}
.bd-t-state{margin-left:auto;font-weight:600;color:#555;font-size:13px}
.bd-t-dot{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:4px}
.bd-t-bar{height:8px;background:#e4e6ea;border-radius:4px;overflow:hidden;margin:6px 0 4px}
.bd-t-bar>div{height:100%;background:#3fa535;border-radius:4px;transition:width .4s}
.bd-t-cur{font-size:12px;color:#666;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bd-t-err{font-size:12px;color:#c1121f}
.bd-chart svg{width:100%;height:auto;display:block;border-radius:12px;border:1px solid #eee}
.bd-t-btns{display:flex;gap:8px;flex-wrap:wrap}
.bd-t-btns a.bd-cardbtn{text-decoration:none;display:inline-block}
.bd-t-extra th,.bd-t-extra td{color:#666}
/* ---------- 遊戲畫面：3D 佔滿，HUD 疊在上面 ---------- */
.bd-statew{display:none!important}
.bd-3dwrap{position:absolute!important;inset:0;margin:0!important;width:auto!important;height:auto!important}
.bd-3dwrap>.widget-html-content{height:100%}
.bd-3dhost{position:absolute;inset:0;background:#cfd9e2}
.bd-3dhost canvas{width:100%!important;height:100%!important;display:block;touch-action:none}
.bd-3dbar,.bd-3dover{display:none!important}
.bd-3dhint{position:absolute;left:50%;transform:translateX(-50%);top:58px;font-size:12px;color:#fff;background:rgba(0,0,0,.4);border-radius:999px;
  padding:2px 10px;pointer-events:none;white-space:nowrap}
.bd-3dmsg{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;text-align:center;color:#334;font-size:16px;padding:40px}
.bd-stats{position:absolute;top:58px;left:12px;z-index:2;background:rgba(0,0,0,.62);color:#9ef7c8;font:12px/1.5 ui-monospace,monospace;padding:5px 9px;border-radius:8px;pointer-events:none;white-space:pre}
.bd-rec{display:none;position:absolute;left:12px;bottom:12px;font:bold 13px monospace;color:#ff4d4d;text-shadow:0 0 3px #000;pointer-events:none}
.bd-cctv .bd-rec{display:block}
.bd-cctv canvas{filter:grayscale(.45) contrast(1.15) brightness(1.05)}
.bd-cctv:after{content:'';position:absolute;inset:0;pointer-events:none;
  background:repeating-linear-gradient(0deg,rgba(0,0,0,.08) 0 2px,transparent 2px 4px),radial-gradient(ellipse at center,transparent 55%,rgba(0,0,0,.45))}
.bd-recbadge{display:none;position:absolute;left:50%;transform:translateX(-50%);top:58px;font:bold 13px system-ui,sans-serif;color:#fff;
  background:rgba(214,40,40,.85);border-radius:999px;padding:3px 12px;pointer-events:none;animation:bdblink 1.6s infinite}
.bd-recdone{display:none;position:absolute;right:12px;bottom:110px;font-size:13px;background:rgba(255,255,255,.92);border-radius:10px;padding:4px 10px}
.bd-recbtn .bd-rec-on{display:none}.bd-recording .bd-recbtn .bd-rec-on{display:inline}.bd-recording .bd-recbtn .bd-rec-off{display:none}
.bd-recording .bd-menubtn{background:#d62828}
/* 小標籤（左上、右上） */
.bd-hudw{position:absolute!important;top:12px;left:12px;z-index:5;margin:0!important;width:auto!important;max-width:60%}
.bd-statusw{position:absolute!important;top:12px;right:64px;z-index:5;margin:0!important;width:auto!important;max-width:46%}
.bd-menuw{position:absolute!important;top:12px;right:12px;z-index:9;margin:0!important;width:auto!important;overflow:visible!important}
.bd-menuw>.widget-html-content{overflow:visible}
.bd-hud,.bd-chips{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.bd-chips{justify-content:flex-end}
.bd-chip{display:inline-flex;align-items:center;gap:6px;background:rgba(15,29,43,.62);color:#fff;border-radius:999px;padding:6px 12px;
  font-size:14px;font-weight:700;line-height:1.2;border:1px solid rgba(255,255,255,.18);backdrop-filter:blur(6px);white-space:nowrap}
.bd-chip-bad{background:rgba(214,40,40,.8)}
.bd-chip-lv{color:#ffd166}
.bd-chip-sub{font-weight:500;opacity:.8;font-size:12px}
.bd-chipbtn{cursor:pointer;font-family:inherit;border-radius:999px!important}
.bd-chipbtn:hover{background:rgba(15,29,43,.85)}
.bd-menubtn{width:42px;justify-content:center;padding:6px 0;font-size:17px}
.bd-menu{position:relative}
.bd-menulist{display:none;position:absolute;right:0;top:44px;min-width:210px;background:rgba(15,29,43,.94);border-radius:14px;padding:6px;
  box-shadow:0 10px 26px rgba(0,0,0,.4);backdrop-filter:blur(8px)}
.bd-menu-open .bd-menulist{display:block}
.bd-mi{display:block;width:100%;text-align:left;background:none;border:0;color:#fff;padding:9px 12px;border-radius:9px;font-size:14px;
  cursor:pointer;font-family:inherit}
.bd-mi:hover{background:rgba(255,255,255,.14)}
.bd-only-popped{display:none!important}
.bendan-popped .bd-only-popped{display:block!important}
.bendan-popped .bd-hide-popped{display:none!important}
/* 對話框：只顯示最後一句 */
.bd-dlgw{position:absolute!important;left:50%;bottom:72px;transform:translateX(-50%);width:min(780px,84%)!important;z-index:5;
  margin:0!important;pointer-events:none}
.bd-dlg{background:rgba(10,14,20,.62);color:#fff;border-radius:16px;padding:6px 20px 10px;text-align:center;backdrop-filter:blur(4px);
  box-shadow:0 6px 20px rgba(0,0,0,.25)}
.bd-dlg-name{font-size:12px;font-weight:800;color:#ffd166;margin-bottom:1px}
.bd-dlg-text{font-size:max(16px,1.75cqw);font-weight:700;line-height:1.4;text-shadow:0 2px 4px rgba(0,0,0,.5)}
/* 輸入列：淡淡的，電腦內建聽寫會把話打進這裡 */
.bd-inputbar{position:absolute!important;left:50%;bottom:16px;transform:translateX(-50%);width:min(780px,84%)!important;z-index:6;
  margin:0!important;gap:6px;align-items:center;background:rgba(10,14,20,.3);border-radius:999px;padding:5px 6px!important;
  backdrop-filter:blur(4px);opacity:.82;transition:opacity .2s}
.bd-inputbar:hover,.bd-inputbar:focus-within{opacity:1}
.bd-inputbar .bendan-cmd{flex:1 1 auto!important;width:auto!important;margin:0!important}
.bd-inputbar .bendan-cmd input{background:rgba(255,255,255,.16)!important;color:#fff!important;border:1px solid rgba(255,255,255,.28)!important;
  border-radius:999px!important;height:40px!important;font-size:16px!important;padding:0 16px!important}
.bd-inputbar .bendan-cmd input::placeholder{color:rgba(255,255,255,.62)}
.bd-inputbar .widget-button{height:40px!important;border-radius:999px!important;margin:0!important;font-weight:bold}
.bd-inputbar .widget-html{margin:0!important}
.bendan-send{width:48px!important;background:rgba(255,255,255,.85)!important}
.bendan-stop{width:76px!important}
.bd-mic{font-size:19px;height:40px;width:44px;border-radius:999px!important;border:1px solid rgba(255,255,255,.3);background:rgba(255,255,255,.16);cursor:pointer}
.bd-mic.on{background:#ffe3e3;border-color:#e63946;animation:bdpulse 1s infinite}
@keyframes bdpulse{50%{transform:scale(1.1)}}
/* 🎤 持續聆聽：藏起輸入框和送出鈕，改顯示「聆聽中」（瀏覽器辨識時顯示正在聽到的字） */
.bd-micwrap{display:flex;align-items:center;gap:8px}
.bd-listen{display:none;color:#fff;font-size:15px;font-weight:700;max-width:min(520px,60vw);overflow:hidden;
  white-space:nowrap;text-overflow:ellipsis;text-shadow:0 1px 3px rgba(0,0,0,.6)}
.bd-inputbar.bd-listening .bendan-cmd,.bd-inputbar.bd-listening .bendan-send{display:none!important}
.bd-inputbar.bd-listening .widget-html:has(.bd-mic){flex:1 1 auto}
.bd-inputbar.bd-listening .bd-listen{display:block}
/* 📜 紀錄（右側，預設收起來） */
.bd-logw{position:absolute!important;top:60px;right:12px;bottom:150px;width:min(380px,42%)!important;z-index:7;margin:0!important;
  display:none!important;overflow:auto!important;background:rgba(255,253,247,.96);border-radius:14px;padding:8px 12px!important;
  box-shadow:0 8px 24px rgba(0,0,0,.3)}
.bd-log-open .bd-logw{display:block!important}
.bd-log-h{font-weight:800;margin:6px 0 2px;font-size:14px}
/* 結算卡片、說明面板 */
.bd-resultw{position:absolute!important;left:50%;top:54%;transform:translate(-50%,-50%);z-index:8;margin:0!important;width:min(520px,92%)!important;max-height:78%;overflow-y:auto}
/* CSS 滿版降級（當 JupyterLab 內嵌環境忽略原生 requestFullscreen 時使用） */
.bendan-game.bd-fullview{position:fixed!important;inset:0;width:100vw!important;height:100vh!important;max-width:none!important;z-index:2147483000;background:#000}
.bendan-game.bd-fullview .bendan-stage{width:100vw!important;height:100vh!important;border-radius:0!important}
.bd-result{background:rgba(255,253,247,.97);border-radius:20px;padding:16px 20px;box-shadow:0 14px 40px rgba(0,0,0,.45);border:4px solid #2a9d8f}
.bd-result-fail{border-color:#d62828}
.bd-res-title{font-size:26px;font-weight:900;color:#2a9d8f}
.bd-result-fail .bd-res-title{color:#d62828}
.bd-res-stars{font-size:26px}
.bd-res-reason{font-size:15px;font-weight:700;margin:2px 0}
.bd-res-line{font-size:15px;margin:6px 0}
.bd-res-table{font-size:13px;border-collapse:collapse;width:100%}
.bd-res-table td{padding:2px 4px;border-bottom:1px dashed #eadfc8}
.bd-res-table td:last-child{text-align:right}
.bd-res-quote,.bd-res-ach{font-size:13px;color:#555;margin-top:6px}
.bd-res-btns{display:flex;gap:8px;justify-content:center;margin-top:12px;flex-wrap:wrap}
.bd-cardbtn{font-size:15px;font-weight:800;padding:8px 16px;border-radius:999px;border:2px solid #ccc;background:#fff;cursor:pointer;color:#222}
.bd-cardbtn-go{background:linear-gradient(180deg,#8be26a,#3fa535);color:#fff;border-color:#fff}
.bd-extraw{position:absolute!important;left:50%;top:50%;transform:translate(-50%,-50%);width:min(760px,90%)!important;max-height:80%;
  overflow:auto!important;z-index:9;margin:0!important;background:#fffdf7;border-radius:16px;padding:12px 16px!important;
  box-shadow:0 14px 40px rgba(0,0,0,.45);color:#222}
.bd-extra-close{float:right}
/* 🙈 隱藏介面（root 加上 bd-noui）：只剩 3D 畫面，乾淨的畫面方便錄影；提示 toast 不在這些元素裡，所以還看得到 */
.bd-noui .bd-gamescreen>:not(.bd-3dwrap),.bd-noui .bd-3dhost>:not(canvas){display:none!important}
.bd-showui{display:none;position:fixed;right:14px;bottom:14px;z-index:2147483001;align-items:center;gap:4px;padding:6px 12px;
  border-radius:999px;border:1px solid rgba(255,255,255,.35);background:rgba(15,29,43,.72);color:#fff;font-size:13px;font-weight:bold;
  cursor:pointer;opacity:.55;transition:opacity .15s;backdrop-filter:blur(6px)}
.bd-showui:hover{opacity:1}
.bd-noui:not(.bd-noui-silent) .bd-showui{display:inline-flex}
/* 🌙 夜間、🔒 錄影鎖定機位：開著時選單裡的那一項亮起來 */
.bd-night .bd-mi[data-act=night],.bd-cam-locked .bd-lockbtn{background:#ffb703;color:#222;font-weight:bold}
.bd-toast{display:none;position:fixed;left:50%;bottom:24px;transform:translateX(-50%);z-index:10000;width:min(760px,92vw);
  background:#fff3cd;border:1px solid #f0ad4e;border-radius:12px;padding:10px 14px;font-size:13px;line-height:1.7;
  color:#222;box-shadow:0 8px 24px rgba(0,0,0,.18)}
.bd-btn{font-size:14px;padding:5px 10px;border-radius:8px;border:1px solid #bbb;background:#fff;cursor:pointer;margin-left:4px;color:#222}
.bd-thinking i{animation:bdblink 1.2s infinite;font-style:normal;font-weight:bold}
.bd-thinking i:nth-child(2){animation-delay:.2s}.bd-thinking i:nth-child(3){animation-delay:.4s}
.bd-blink{animation:bdblink .8s infinite}
@keyframes bdblink{0%,100%{opacity:.15}50%{opacity:1}}
.bendan-game [data-cmd]{cursor:pointer}.bendan-game [data-cmd]:hover{text-decoration:underline}
kbd{border:1px solid #bbb;border-bottom-width:2px;border-radius:4px;padding:0 4px;font-size:11px;background:#fafafa}
"""

GAME_JS = r"""
var tries = 0;
(function boot() {
  var root = el.closest('.bendan-game');
  if (!root) { if (tries++ < 60) setTimeout(boot, 100); return; }
  if (root.__bendan) return;
  root.__bendan = true;
  var q = function (s) { return root.querySelector(s); };
  var input = function () { return q('.bendan-cmd input'); };
  var hist = [], hpos = 0, ph = null, rec = null, toastTimer = null;

  function toast(msg, ms) {
    var t = q('.bd-toast'); if (!t) return;
    t.innerHTML = msg; t.style.display = 'block';
    clearTimeout(toastTimer);
    if (ms !== 0) toastTimer = setTimeout(function () { t.style.display = 'none'; }, ms || 6000);
  }
  function clickBtn(cls) { var b = q('.' + cls); if (b && !b.disabled) b.click(); }
  var lastPhysKey = 0, dictateTimer = null;
  var DICTATE_SEND_MS = 1500;         // 系統語音聽寫（Win+H / fn 兩下）直接打進輸入框：停講 1.5 秒自動送出
  var INTERIM_COMMIT_MS = 1200;       // 瀏覽器 SpeechRecognition 卡在 interim 不給 isFinal：停講 1.2 秒自動送出
  function send(text, src) {
    clearTimeout(dictateTimer); dictateTimer = null;
    var i = input();
    var raw = text !== undefined ? String(text) : (i ? i.value : '');
    var v = raw.trim();
    if (!v) return;
    hist.push(v); hpos = hist.length;
    if (i) i.value = '';
    var source = src || (listen.on ? 'voice' : 'text');
    if (source === 'voice' && tts.audioPlaying) stopTTS();
    // 走帶有唯一 id 的 .bendan-act 通道送給 Python，避免 ipywidgets W.Text 連續兩次 change 被合併、或輸入框隱藏時送不出去
    if (q('.bendan-act input')) {
      py('cmd', { text: v, source: source });
      return;
    }
    if (!i) return;
    i.value = ''; i.dispatchEvent(new Event('change', { bubbles: true }));
    i.value = v; i.dispatchEvent(new Event('change', { bubbles: true }));
  }
  // HTML 按鈕 → Python：寫進隱藏的文字框（.bendan-act），Python 的 _on_act 會收到
  function py(name, arg) {
    var box = q('.bendan-act input'); if (!box) return;
    box.value = JSON.stringify({ a: name, v: arg === undefined ? null : arg, id: Date.now() + Math.random() });
    box.dispatchEvent(new Event('change', { bubbles: true }));
  }
  function menu(open) { root.classList.toggle('bd-menu-open', open === undefined ? !root.classList.contains('bd-menu-open') : open); }
  // 畫質：存在 localStorage，3D 載入後套用；設定面板上標出現在用的是哪一個
  function quality() {        // 回傳 [模式, 目前那一級]：模式是 auto（自動）或 low／mid／high
    var b = root.__bendan3d;
    if (b && b.perf) { var p = b.perf(); return [p.mode || p.quality, p.quality]; }
    try { var k = localStorage.getItem('bendan-quality') || 'auto'; return [k, k === 'auto' ? '' : k]; } catch (err) { return ['auto', '']; }
  }
  var QNAME = { low: '低', mid: '中', high: '高' };
  function markQuality() {
    var cur = quality();
    root.querySelectorAll('[data-q]').forEach(function (b) {
      var k = b.getAttribute('data-q');
      b.classList.toggle('on', k === cur[0]);
      if (k === 'auto') b.textContent = cur[0] === 'auto' && cur[1] ? '自動（' + QNAME[cur[1]] + '）' : '自動';
    });
  }
  function setQuality(k) {
    try { localStorage.setItem('bendan-quality', k); } catch (err) { }
    var b = root.__bendan3d; if (b && b.setQuality) b.setQuality(k);
    markQuality();
  }
  root.__bendanMarkQuality = markQuality;
  setTimeout(markQuality, 300);
  // 🧪 測試結果：把長條圖（SVG）畫到 canvas，存成 PNG（彈出視窗裡也能用：用元素自己的 document／window）
  function saveChart(btn) {
    var box = btn.closest('.bd-test'), svg = box && box.querySelector('.bd-chart svg');
    if (!svg) return;
    var doc = root.ownerDocument, win = doc.defaultView || window;
    var w = +svg.getAttribute('width') || 720, h = +svg.getAttribute('height') || 400, k = 2;
    var img = new win.Image();
    img.onload = function () {
      var c = doc.createElement('canvas'); c.width = w * k; c.height = h * k;
      var g = c.getContext('2d'); g.scale(k, k); g.drawImage(img, 0, 0, w, h);
      c.toBlob(function (blob) {
        var a = doc.createElement('a'); a.href = win.URL.createObjectURL(blob);
        a.download = btn.getAttribute('data-name') || 'bendan_test.png';
        doc.body.appendChild(a); a.click();
        setTimeout(function () { win.URL.revokeObjectURL(a.href); a.remove(); }, 2000);
        toast('💾 圖片下載好了。', 3000);
      }, 'image/png');
    };
    img.onerror = function () { toast('存圖片失敗：可以直接在圖上按右鍵「另存圖片」。', 6000); };
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(new XMLSerializer().serializeToString(svg));
  }


  root.addEventListener('keydown', function (e) {
    var i = input();
    if (i && e.target === i) {
      if (e.code && e.code !== 'Fn' && !e.metaKey && !e.ctrlKey && !e.altKey) {
        lastPhysKey = Date.now();
        clearTimeout(dictateTimer); dictateTimer = null;
      }
      if (e.key === 'Enter') {
        if (e.isComposing || e.keyCode === 229) return;          // 中文輸入法還在選字
        e.preventDefault(); e.stopPropagation(); send(); return;
      }
      if (e.key === 'ArrowUp' && hist.length) { e.preventDefault(); hpos = Math.max(0, hpos - 1); i.value = hist[hpos]; return; }
      if (e.key === 'ArrowDown' && hist.length) { e.preventDefault(); hpos = Math.min(hist.length, hpos + 1); i.value = hist[hpos] || ''; return; }
    }
    if (e.key === 'Escape') {
      e.preventDefault();
      if (root.classList.contains('bd-menu-open')) { menu(false); return; }
      if (root.classList.contains('bd-fullview') && root.ownerDocument.fullscreenElement !== root) {
        root.classList.remove('bd-fullview', 'bd-noui', 'bd-noui-silent');
        return;
      }
      clickBtn('bendan-stop'); return;
    }
    if (typing(e) || e.ctrlKey || e.metaKey || e.altKey || e.isComposing) return;
    var k = (e.key || '').toLowerCase();
    if (k === 'f') { e.preventDefault(); e.stopPropagation(); fullscreen(); }
    else if (k === 'h') { e.preventDefault(); e.stopPropagation(); setUIHidden(!isUIHidden(), true); }
    else if (k === 'n') { e.preventDefault(); e.stopPropagation(); toggleNight(); }
  }, true);
  // 隱藏介面後焦點可能掉回 JupyterLab：在 document 層補聽 H，確保隨時按 H 都叫得回來
  document.addEventListener('keydown', function (e) {
    if (!root.isConnected || !isUIHidden()) return;
    if (root.contains(e.target) || typing(e) || e.ctrlKey || e.metaKey || e.altKey || e.isComposing) return;
    if ((e.key || '').toLowerCase() === 'h') { e.preventDefault(); e.stopPropagation(); setUIHidden(false, true); }
  }, true);
  function typing(e) {                                  // 正在輸入框打字時，F／H／N 是字不是快捷鍵
    var t = e.target;
    return !!t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
  }
  function scheduleDictateSend(e) {                     // 系統語音聽寫（Win+H / fn 兩下）只改輸入框不按 Enter：停講 1.5 秒自動送出
    var i = input();
    if (!i || e.target !== i) return;
    clearTimeout(dictateTimer); dictateTimer = null;
    if (e.isComposing || !i.value.trim()) return;
    if (Date.now() - lastPhysKey <= 600) return;        // 剛按過實體鍵盤（含注音輸入法）→ 交給玩家自己按 Enter
    var snap = i.value;
    dictateTimer = setTimeout(function () {
      dictateTimer = null;
      var cur = input();
      if (!cur || cur.value !== snap || !cur.value.trim()) return;
      if (isEchoText(cur.value)) { cur.value = ''; return; }
      send(cur.value, 'voice');
    }, DICTATE_SEND_MS);
  }
  root.addEventListener('input', scheduleDictateSend, true);
  root.addEventListener('compositionend', scheduleDictateSend, true);

  var PY_ACTS = { back: 1, reset: 1, next: 1, home: 1, info: 1, 'close-extra': 1, tts: 1 };
  root.addEventListener('click', function (e) {
    var a = e.target.closest('[data-act]');
    if (!a) {
      if (!e.target.closest('.bd-menu')) menu(false);              // 點選單外面：關掉選單
      var c = e.target.closest('[data-cmd]');
      if (c) { var i = input(); if (i) { i.value = c.getAttribute('data-cmd'); i.focus(); } }
      return;
    }
    var act = a.getAttribute('data-act');
    if (act !== 'menu' && a.closest('.bd-menulist')) menu(false);   // 選了選單裡的東西就收起來
    if (PY_ACTS[act]) { py(act); return; }
    if (act === 'menu') menu();
    else if (act === 'log') root.classList.toggle('bd-log-open');
    else if (act === 'popout') popout();
    else if (act === 'inline') { root.classList.add('bd-inline'); setTimeout(function () { var i = input(); if (i) i.focus(); }, 200); }
    else if (act === 'dock') dock(false);
    else if (act === 'fullscreen') fullscreen();
    else if (act === 'hideui') setUIHidden(true, true);
    else if (act === 'showui') setUIHidden(false, true);
    else if (act === 'night') toggleNight();
    else if (act === 'rec-lock') { var b7 = root.__bendan3d; if (b7 && b7.toggleAutoCut) b7.toggleAutoCut(); else toast('🔒 3D 畫面還沒載入好，等一下再按。', 5000); }
    else if (act === 'cam') { var b3 = root.__bendan3d; if (b3 && b3.cycleCam) b3.cycleCam(); }
    else if (act === 'quality') { var b4 = root.__bendan3d; if (b4 && b4.cycleQuality) b4.cycleQuality(); markQuality(); }
    else if (act === 'quality-set') setQuality(a.getAttribute('data-q'));
    else if (act === 'stats') { var b5 = root.__bendan3d; if (b5 && b5.toggleStats) b5.toggleStats(); }
    else if (act === 'rec') { var b6 = root.__bendan3d; if (b6 && b6.toggleRec) b6.toggleRec(); else toast('🎬 3D 畫面還沒載入好，等一下再按。', 5000); }
    else if (act === 'mic') { if (micMode() !== 'whisper') mic(a); }
    else if (act === 'close-toast') { var t = q('.bd-toast'); if (t) t.style.display = 'none'; }
    else if (act === 'save-chart') saveChart(a);
  });

  function popout() {
    if (root.__win && !root.__win.closed) { root.__win.focus(); return; }
    var sw = (window.screen && window.screen.availWidth) || 1400, sh = (window.screen && window.screen.availHeight) || 900;
    var w = window.open('', '', 'width=' + Math.min(1440, sw) + ',height=' + Math.min(900, sh));
    if (!w) { toast('😵 遊戲視窗被瀏覽器擋住了：點網址列右邊「已封鎖彈出式視窗」的圖示 → 一律允許，再按一次。也可以按「在這裡玩」。', 12000); return; }
    var d = w.document;
    d.open();
    d.write('<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
            '<title>笨笨掃地機</title></head><body></body></html>');
    d.close();
    document.querySelectorAll('style, link[rel="stylesheet"]').forEach(function (n) {
      var c = n.cloneNode(true); if (n.tagName === 'LINK') c.href = n.href; d.head.appendChild(c);
    });
    (document.adoptedStyleSheets || []).forEach(function (sh) {
      try {
        var st = d.createElement('style');
        st.textContent = Array.prototype.map.call(sh.cssRules, function (r) { return r.cssText; }).join('\n');
        d.head.appendChild(st);
      } catch (err) { /* 跨網域的樣式表讀不到，略過 */ }
    });
    Array.prototype.forEach.call(document.body.attributes, function (a) {
      if (a.name !== 'class' && a.name !== 'style') d.body.setAttribute(a.name, a.value);
    });
    d.body.className = document.body.className + ' bendan-popup-body';
    ph = document.createElement('div');
    ph.className = 'bd-placeholder';
    ph.innerHTML = '🪟 遊戲正在獨立視窗裡進行（找不到的話看看其他視窗）。關掉那個視窗，遊戲就會回到這裡。 ';
    var back = document.createElement('button');
    back.className = 'bd-btn'; back.textContent = '⤓ 把遊戲拉回這裡';
    back.onclick = function () { dock(false); };
    ph.appendChild(back);
    root.parentNode.insertBefore(ph, root);
    d.body.appendChild(root);
    root.classList.add('bendan-popped');
    root.classList.remove('bd-inline');
    root.__win = w;
    w.addEventListener('pagehide', function () { dock(true); });
    window.addEventListener('beforeunload', function () { try { w.close(); } catch (err) {} });
    if (root.__bendan3d && root.__bendan3d.resumeLoop) root.__bendan3d.resumeLoop();
    setTimeout(function () { var i = input(); if (i) i.focus(); }, 200);
  }
  function dock(fromClose) {
    var w = root.__win; root.__win = null;
    if (ph && ph.isConnected) { ph.parentNode.insertBefore(root, ph); ph.remove(); }
    ph = null;
    root.classList.remove('bendan-popped', 'bd-menu-open');
    if (!fromClose) root.classList.add('bd-inline');            // 按「拉回 Notebook」：在 Notebook 裡繼續玩
    if (!fromClose && w && !w.closed) w.close();
    if (root.__bendan3d && root.__bendan3d.resumeLoop) root.__bendan3d.resumeLoop();
  }
  function fullscreen() {
    var d = root.ownerDocument;
    if (d.fullscreenElement) { d.exitFullscreen(); return; }
    if (root.classList.contains('bd-fullview')) { root.classList.remove('bd-fullview', 'bd-noui', 'bd-noui-silent'); return; }
    if (root.requestFullscreen) {
      try {
        var p = root.requestFullscreen();
        if (p && p.catch) p.catch(function () { root.classList.add('bd-fullview'); toast('⛶ 已切換為滿版模式（按 F 或 ⛶ 退出）。', 3500); });
      } catch (err) {
        root.classList.add('bd-fullview'); toast('⛶ 已切換為滿版模式（按 F 或 ⛶ 退出）。', 3500); return;
      }
      setTimeout(function () {
        if (d.fullscreenElement !== root && !root.classList.contains('bd-fullview')) {
          root.classList.add('bd-fullview'); toast('⛶ 已切換為滿版模式（按 F 或 ⛶ 退出）。', 3500);
        }
      }, 300);
    } else {
      root.classList.add('bd-fullview'); toast('⛶ 已切換為滿版模式（按 F 或 ⛶ 退出）。', 3500);
    }
  }
  root.tabIndex = -1;                                   // 點 3D 畫面也會讓遊戲拿到焦點，F／H／N 快捷鍵才收得到
  root.addEventListener('fullscreenchange', function () {
    var fs = root.ownerDocument.fullscreenElement === root;
    if (!fs) root.classList.remove('bd-noui', 'bd-noui-silent');   // 離開全螢幕時把介面叫回來，不會卡在藏起來的狀態
  });
  function isUIHidden() { return root.classList.contains('bd-noui'); }
  function setUIHidden(on, notify) {                    // 🙈 隱藏介面：只剩 3D 畫面（root 的 class bd-noui）
    var hide = !!on;
    root.classList.toggle('bd-noui', hide);
    root.classList.toggle('bd-noui-silent', hide && !notify);
    if (hide) { try { root.focus({ preventScroll: true }); } catch (e) {} }
    if (notify && hide) toast('🙈 介面藏起來了，只剩遊戲畫面。按 <kbd>H</kbd> 或點右下角「👁️ 顯示介面」叫回來。', 3500);
    return isUIHidden();
  }
  function toggleNight() {
    var b3 = root.__bendan3d;
    if (b3 && b3.toggleNight) b3.toggleNight(); else toast('🌙 3D 畫面還沒載入好，等一下再按。', 5000);
  }
  // 給自動化腳本用（錄乾淨的畫面）：hideUI(true／false) 不跳提示；isUIHidden()；fullscreen() 切換真正的全螢幕
  root.__bendanUI = { hideUI: function (on) { return setUIHidden(on, false); }, isUIHidden: isUIHidden, fullscreen: fullscreen,
                      isFullscreenLayout: function () { return root.ownerDocument.fullscreenElement === root; } };
  // ---- 🎤 麥克風：點一下＝持續聆聽（再點一下關閉）；Whisper 模式按住＝講一句、放開送出 ----
  // 持續聆聽時藏起輸入框和送出鈕（.bd-inputbar 加上 bd-listening），旁邊顯示「聆聽中」。
  // 笨笨講話時麥克風照樣開著：用「回音模型」（makeEchoGate）預估笨笨的聲音漏進麥克風有多大，
  // 只有明顯蓋過預估回音的聲音才算主人開口（插話），笨笨自己的聲音不會變成指令。
  var HOLD_MS = 350;                 // 按住超過這麼久＝按住講一句
  var TTS_GUARD_MS = 400;            // 系統語音（speechSynthesis）卡死防護用：講完後這麼久內還算在講
  var VAD_MIN_RMS = 0.012;           // 音量切句：門檻至少這麼大（另外跟著背景噪音調高：噪音 × 3）
  var VAD_MAX_THR = 0.04;            // 門檻硬上限：背景噪音估得再高，正常講話（RMS 約 0.05～0.3）一定過得了
  var NOISE_WIN_MS = 5000;           // 背景噪音＝最近 5 秒（笨笨沒講話時）最小的音量；講話有停頓，推不高它
  var ECHO_TAIL_MS = 600;            // 笨笨講完後這段時間的聲音還算回音（喇叭延遲＋房間殘響）
  var ECHO_LAG_S = 0.4;              // 麥克風聽到回音最多比播放進度晚這麼久
  var ECHO_CAL_MS = 6000;            // 回音校正：用最近 6 秒笨笨講話時「麥克風音量／播放音量」的比例
  var ECHO_CAL_MIN_MS = 700;         // 校正資料不到這麼多時先不准插話，免得一開始就被自己的聲音打斷
  var BARGE_MS = 300;                // 蓋過預估回音持續這麼久＝主人插話，笨笨立刻閉嘴
  var VAD_PREROLL_MS = 300;          // 開口前多留一點，第一個字才不會被切掉
  var VAD_PREROLL_ECHO_MS = 150;     // 笨笨講話中開口：前置縮短，少收一點笨笨的聲音
  var VAD_SILENCE_MS = 800;          // 安靜這麼久＝一句講完
  var VAD_MAX_MS = 15000;            // 一句最長 15 秒
  var VAD_MIN_VOICE_MS = 300;        // 有聲音的部分太短（咳嗽、碰到桌子）就丟掉
  var recState = null, pressing = false, pressT = 0, pressTimer = null, pressN = 0;
  var listen = { on: false, mode: '', mic: null, seg: null, pre: [], preN: 0, guard: null, fails: 0, lastAt: 0, interimTimer: null, interimText: '', uttAt: 0 };
  // ==ECHOGATE==（純計算、不碰畫面：tests/test_voice.py 會把這段抽出來用 node 跑模擬）
  function makeEchoGate(C) {
    // 每一小段麥克風聲音（frame）判斷「是不是主人在講話」：
    // 1. 背景噪音門檻＝最近 C.noiseWinMs 內（笨笨沒講話時）最小音量 × 3，夾在 [C.minRms, C.maxThr]。
    //    用最小值而不是平均：講話一定有停頓，講再多次也推不高；而且停講 noiseWinMs 內一定回到真正的背景噪音。
    // 2. 笨笨講話中（ref 不是 null）：門檻再加上「預估回音」＝校正比例 k × 播放音量 ref.v × C.margin，
    //    k 是最近 C.calWinMs 笨笨講話時「麥克風音量／播放音量」的高百分位數；資料不夠時不准插話。
    //    這個門檻只在笨笨講話（＋殘響 tail）時有效，笨笨一閉嘴就回到背景噪音門檻。
    // 3. 蓋過門檻累積 C.bargeMs（中間安靜超過 200 ms 就重算）＝插話（barge）。蓋過門檻的那幾段不拿來校正，主人插話不會把 k 推高。
    // 4. 插話後 C.checkMs 內麥克風就安靜了（笨笨一閉嘴「主人」也不見了），而且連續兩次都這樣＝其實是回音變大
    //    （例如喇叭調大聲）：丟掉舊校正、用那幾段重學，之後就不會一直被自己打斷。只有一次可能是主人講了很短的「停」。
    var nz = [], cal = { env: [], flat: [] }, run = 0, quiet = 0, pend = [], fb = null, strikes = 0, log = [];
    function floor(now) {
      while (nz.length && now - nz[0].t > C.noiseWinMs) nz.shift();
      var m = Infinity;
      for (var i = 0; i < nz.length; i++) if (nz[i].v < m) m = nz[i].v;
      return m === Infinity ? C.minRms / 3 : m;
    }
    function noiseThr(now) { return Math.min(C.maxThr, Math.max(C.minRms, floor(now) * 3)); }
    function k(kind) {
      var a = cal[kind] || [], ms = 0;
      for (var i = 0; i < a.length; i++) ms += a[i].ms;
      if (ms < C.calMinMs) return null;
      var s = a.map(function (x) { return x.v; }).sort(function (x, y) { return x - y; });
      return s[Math.min(s.length - 1, Math.floor(C.pct[kind] * s.length))];
    }
    function calPush(kind, v, ms) {
      var a = cal[kind], tot = 0, j;
      a.push({ v: v, ms: ms });
      for (j = a.length; j > 0 && tot < C.calWinMs;) tot += a[--j].ms;
      if (j > 0) a.splice(0, j);
    }
    return {
      floor: floor, noiseThr: noiseThr, k: k,
      resetNoise: function () { nz = []; run = 0; quiet = 0; pend = []; fb = null; },
      frame: function (rms, ms, now, ref) {
        if (!ref) nz.push({ t: now, v: rms });               // 笨笨在講話時不更新背景噪音（那是回音不是噪音）
        var thr = noiseThr(now), loud;
        if (ref) {
          var kk = k(ref.kind);
          thr = Math.max(thr, kk === null ? Infinity : kk * ref.v * C.margin[ref.kind]);
        }
        loud = rms > thr;
        if (ref && ref.strong) {
          if (!loud) calPush(ref.kind, rms / ref.v, ms);
          else pend.push({ kind: ref.kind, v: rms / ref.v, ms: ms });
        }
        var barge = false;
        if (ref && loud) {
          run += ms; quiet = 0; barge = run >= C.bargeMs;
          if (barge && !fb && pend.length) fb = { t: now, kind: pend[0].kind, pend: pend.slice(), loudMs: 0 };
        } else if (ref) { quiet += ms; if (quiet >= 200) { run = 0; pend = []; } }
        else { run = 0; quiet = 0; pend = []; }
        if (fb && now > fb.t) {
          if (loud) fb.loudMs += ms;
          if (now - fb.t >= C.checkMs) {
            if (fb.loudMs >= C.bargeMs) strikes = 0;
            else if (++strikes >= 2) { cal[fb.kind] = fb.pend.filter(function (x) { return x.kind === fb.kind; }); strikes = 0; }
            fb = null;
          }
        }
        log.push({ t: now, ms: ms, echo: !!ref, loud: loud });
        while (log.length && now - log[0].t > 20000) log.shift();
        return { loud: loud, echo: !!ref, thr: thr, barge: barge };
      },
      since: function (t0) {                                 // t0 之後：笨笨有沒有講話、主人的聲音（蓋過門檻）有多久
        var echo = false, userMs = 0;
        for (var i = 0; i < log.length; i++) if (log[i].t >= t0) { if (log[i].echo) echo = true; if (log[i].loud) userMs += log[i].ms; }
        return { echo: echo, userMs: userMs };
      }
    };
  }
  // ==/ECHOGATE==
  var gate = makeEchoGate({ minRms: VAD_MIN_RMS, maxThr: VAD_MAX_THR, noiseWinMs: NOISE_WIN_MS, calWinMs: ECHO_CAL_MS,
                            calMinMs: ECHO_CAL_MIN_MS, bargeMs: BARGE_MS, checkMs: 900,
                            pct: { env: 0.85, flat: 0.9 }, margin: { env: 2, flat: 3 } });
  function ttsPlaying() { var S = window.speechSynthesis; return tts.audioPlaying || !!(S && S.speaking); }
  function echoRef(now, ms) {                           // 笨笨現在的聲音有多大（null＝沒在講話）；env＝照音檔波形，flat＝不知道波形只知道在講
    var a = tts.audio;
    if (tts.audioPlaying && a && (a.ended || a.paused)) { tts.audioPlaying = false; tts.audioEnd = now; }   // 防 onended 沒來卡住
    if (a && (tts.audioPlaying || now - (tts.audioEnd || 0) < ECHO_TAIL_MS)) {
      var env = tts.env;
      if (env && env.a === a && env.v.length) {
        var t = tts.audioPlaying ? a.currentTime : env.dur + (now - tts.audioEnd) / 1000;
        var i0 = Math.max(0, Math.floor((t - ms / 1000 - ECHO_LAG_S) / env.hop)), i1 = Math.min(env.v.length - 1, Math.ceil((t + 0.05) / env.hop));
        var m = env.peak * 0.01;
        for (var i = i0; i <= i1; i++) if (env.v[i] > m) m = env.v[i];
        return { kind: 'env', v: m, strong: tts.audioPlaying && m >= env.peak * 0.2 };
      }
      return { kind: 'flat', v: 1, strong: tts.audioPlaying };
    }
    var S = window.speechSynthesis, sp = ttsBusy() && !!(S && S.speaking);   // ttsBusy() 順便處理 speechSynthesis 卡死
    if (sp || now - (tts.end || 0) < ECHO_TAIL_MS) return { kind: 'flat', v: 1, strong: sp };
    return null;
  }
  function micLevel(rms, ms) {                          // 每一小段麥克風聲音都先過這裡：回傳 { loud, echo }，插話時叫笨笨閉嘴
    var lv = gate.frame(rms, ms, Date.now(), echoRef(Date.now(), ms));
    if (lv.barge && ttsPlaying()) stopTTS();
    return lv;
  }
  function echoEnvelope(b64, a) {                       // 把要播的音檔解碼成音量曲線（每 20 ms 一點），回音模型照它預估
    var OC = window.OfflineAudioContext || window.webkitOfflineAudioContext;
    if (!OC || !b64) return;
    try {
      var bin = atob(b64), buf = new Uint8Array(bin.length);
      for (var i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
      var oc;
      try { oc = new OC(1, 16000, 16000); } catch (err) { oc = new OC(1, 44100, 44100); }
      var done = function (ab) {
        if (tts.audio !== a) return;
        var ch = ab.getChannelData(0), n = Math.max(1, Math.round(ab.sampleRate * 0.02)), out = new Float32Array(Math.ceil(ch.length / n)), peak = 0;
        for (var f = 0; f < out.length; f++) {
          var s = 0, c = 0;
          for (var j = f * n; j < Math.min(ch.length, (f + 1) * n); j += 4) { s += ch[j] * ch[j]; c++; }
          out[f] = Math.sqrt(s / Math.max(1, c)); if (out[f] > peak) peak = out[f];
        }
        if (peak > 0) tts.env = { a: a, v: out, hop: n / ab.sampleRate, dur: ab.duration, peak: peak };
      };
      var p = oc.decodeAudioData(buf.buffer, done, function () { });
      if (p && p.catch) p.catch(function () { });
    } catch (err) { /* 解碼不了：回音模型改用 flat */ }
  }
  function micMode() { var b = q('.bd-mic'); return b ? b.getAttribute('data-stt') : ''; }
  function canRecord() {
    return window.isSecureContext && navigator.mediaDevices && navigator.mediaDevices.getUserMedia;
  }
  function ttsBusy() {                                   // 笨笨正在講話，或剛講完不到 400 ms；避免 Chrome speechSynthesis.speaking 卡死
    var S = window.speechSynthesis, now = Date.now();
    if (S && S.speaking) {
      if (tts.start && now - tts.start > (tts.maxMs || 8000)) {
        try { S.cancel(); } catch (err) { }
        tts.start = 0; tts.end = 0;
        return false;
      }
      tts.end = now; return true;
    }
    return now - (tts.end || 0) < TTS_GUARD_MS;
  }
  function stopTTS() {
    tts.start = 0;
    if (tts.audioPlaying) tts.audioEnd = Date.now();
    tts.audioPlaying = false;
    if (tts.audio) { try { tts.audio.pause(); tts.audio.currentTime = 0; } catch (err) { } }
    try { if (window.speechSynthesis) window.speechSynthesis.cancel(); } catch (err) { }
  }
  function isEchoText(heard) {                          // 文字層第二道防線：聽到的字是不是笨笨剛唸的台詞（跟 Python is_echo_transcript 同一套），絕不擋緊急煞車
    var norm = function (x) {
      return String(x || '').replace(/[（(][^）)]*[）)]/g, '').replace(/[^\u4e00-\u9fffA-Za-z0-9]/g, '').toLowerCase();
    };
    var h = norm(heard), sp = norm(tts.spoken);
    if (!h) return true;
    if (!sp) return false;
    if (/^(停|停止|停下|停下來|煞車|別動|stop)$/i.test(h) && h !== sp) return false;
    if (h.length >= 2 && sp.indexOf(h) !== -1) return true;
    var prev = [];                                      // 最長共同子序列（要照順序）：只是有幾個字一樣（「去客廳掃地」vs「我去廚房掃地」）不算回音
    for (var j = 0; j <= sp.length; j++) prev.push(0);
    for (var i = 1; i <= h.length; i++) {
      var cur = [0];
      for (j = 1; j <= sp.length; j++) cur.push(h[i - 1] === sp[j - 1] ? prev[j - 1] + 1 : Math.max(prev[j], cur[j - 1]));
      prev = cur;
    }
    return h.length >= 2 && prev[sp.length] / h.length >= 0.7;
  }
  async function openMic(frame) {                       // 打開麥克風；拿不到就提示並回傳 null
    var stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch (err) { toast('🎤 拿不到麥克風（' + err.name + '）：請允許這個網站使用麥克風。', 8000); return null; }
    var Ctx = window.AudioContext || window.webkitAudioContext, ctx;
    try { ctx = new Ctx({ sampleRate: 16000 }); } catch (err) { ctx = new Ctx(); }   // 16 kHz＝Whisper 的取樣率
    if (ctx.state === 'suspended') { try { await ctx.resume(); } catch (err) { } }   // await getUserMedia 後 Chrome 可能讓 AudioContext 暫停，務必 resume
    var src = ctx.createMediaStreamSource(stream), node = ctx.createScriptProcessor(frame, 1, 1);
    var mute = ctx.createGain(); mute.gain.value = 0;   // 靜音輸出保持 onaudioprocess 持續觸發，同時避免麥克風聲音漏進喇叭
    src.connect(node); node.connect(mute); mute.connect(ctx.destination);
    return { ctx: ctx, stream: stream, src: src, node: node, mute: mute, rate: ctx.sampleRate };
  }
  function closeMic(m) {
    if (!m) return;
    m.node.onaudioprocess = null;
    try { m.node.disconnect(); m.src.disconnect(); if (m.mute) m.mute.disconnect(); } catch (err) { /* 已經斷開 */ }
    m.stream.getTracks().forEach(function (t) { t.stop(); });
    try { m.ctx.close(); } catch (err) { }
  }
  function frameRms(d) {
    var s = 0;
    for (var k = 0; k < d.length; k += 8) s += d[k] * d[k];
    return Math.sqrt(s / Math.max(1, d.length / 8));
  }
  function ring(btn, rms) {                             // 按鈕外圈跟著音量變大
    if (btn) btn.style.boxShadow = '0 0 0 ' + Math.min(14, rms * 90).toFixed(1) + 'px rgba(230,57,70,.35)';
  }
  function toPcm(chunks) {
    var n = 0; chunks.forEach(function (c) { n += c.length; });
    var pcm = new Int16Array(n), o = 0;
    chunks.forEach(function (c) {
      for (var k = 0; k < c.length; k++) { var v = Math.max(-1, Math.min(1, c[k])); pcm[o++] = v < 0 ? v * 32768 : v * 32767; }
    });
    return pcm;
  }
  // ---- 按住講一句（push-to-talk）----
  async function recStart(btn, id) {
    if (recState) return;
    var m = await openMic(4096);
    if (!m) return;
    if (id !== pressN || !pressing) { closeMic(m); return; }       // 拿到麥克風前就放開了（或改成持續聆聽）
    var chunks = [];
    m.node.onaudioprocess = function (e) {
      var d = e.inputBuffer.getChannelData(0);
      chunks.push(new Float32Array(d));
      ring(btn, frameRms(d));
    };
    recState = { mic: m, chunks: chunks, rate: m.rate };
    recState.timer = setTimeout(function () { recStop(btn); }, 15000);          // 最長 15 秒
    btn.classList.add('on'); btn.textContent = '🔴';
  }
  function recAbort() {
    var r = recState; if (!r) return null; recState = null;
    clearTimeout(r.timer);
    closeMic(r.mic);
    var b = q('.bd-mic'); if (b) { b.classList.remove('on'); b.textContent = '🎤'; b.style.boxShadow = ''; }
    return r;
  }
  function recStop(btn) {
    var r = recAbort(); if (!r) return;
    sendAudio(toPcm(r.chunks), r.rate);
  }
  // ---- 持續聆聽 ----
  function setListenUI(on, text) {
    var b = q('.bd-mic'), bar = q('.bd-inputbar'), lab = q('.bd-listen');
    if (b) { b.classList.toggle('on', on); b.textContent = on ? '🔴' : '🎤'; if (!on) b.style.boxShadow = ''; }
    if (bar) bar.classList.toggle('bd-listening', on);
    if (lab) lab.textContent = on ? (text ? '👂 ' + text : '👂 聆聽中…（再按 🔴 關閉）') : '聆聽中';
  }
  function listenGuard() {                              // 離開遊戲畫面、畫面被重畫掉 → 自動關掉；瀏覽器辨識靜默卡死逾 45 秒自動重啟
    var gs = q('.bd-gamescreen');
    if (!root.isConnected || !q('.bd-mic') || (gs && getComputedStyle(gs).display === 'none')) { contStop(); return; }
    if (listen.on && listen.mode === 'browser' && rec && listen.lastAt && Date.now() - listen.lastAt > 45000) {
      listen.lastAt = Date.now();
      try { rec.stop(); } catch (err) { }
    }
  }
  function contStop() {
    listen.on = false;
    clearInterval(listen.guard); listen.guard = null;
    clearTimeout(listen.interimTimer); listen.interimTimer = null; listen.interimText = '';
    closeMic(listen.mic); listen.mic = null;
    listen.seg = null; listen.pre = []; listen.preN = 0;
    if (rec) { var r = rec; rec = null; try { r.abort(); } catch (err) { } }
    setListenUI(false);
  }
  function contBegin(mode) {
    listen.on = true; listen.mode = mode; listen.fails = 0;
    clearTimeout(listen.interimTimer); listen.interimTimer = null; listen.interimText = '';
    listen.seg = null; listen.pre = []; listen.preN = 0; listen.uttAt = 0;
    gate.resetNoise();                                  // 背景噪音每次開麥克風重新量（回音校正保留，換句話不用重學）
    setListenUI(true);
    clearInterval(listen.guard); listen.guard = setInterval(listenGuard, 1000);
  }
  async function contStart() {                          // Whisper：麥克風一直開著，用音量切出一句一句送去辨識
    if (listen.on || recState) return;
    if (!canRecord()) { toast(MIC_HELP, 0); return; }
    contBegin('whisper');
    var m = await openMic(2048);
    if (!m) { contStop(); return; }
    if (!listen.on) { closeMic(m); return; }            // 等麥克風的時候又被關掉了
    listen.mic = m;
    m.node.onaudioprocess = function (e) { vadFrame(e.inputBuffer.getChannelData(0), m.rate); };
  }
  function vadFrame(d, rate) {
    var L = listen; if (!L.on) return;
    var rms = frameRms(d), ms = d.length / rate * 1000;
    ring(q('.bd-mic'), rms);
    // 笨笨講話時也照樣聽：回音模型判斷是不是主人的聲音（蓋過預估回音才算），插話時 micLevel 會叫笨笨閉嘴
    var lv = micLevel(rms, ms), loud = lv.loud;
    var f = new Float32Array(d);
    if (!L.seg) {
      L.pre.push(f); L.preN += f.length;
      var keep = lv.echo ? VAD_PREROLL_ECHO_MS : VAD_PREROLL_MS;
      while (L.pre.length > 1 && (L.preN - L.pre[0].length) / rate * 1000 >= keep) L.preN -= L.pre.shift().length;
      if (loud) { L.seg = { chunks: L.pre, n: L.preN, voice: ms, silence: 0, echo: lv.echo }; L.pre = []; L.preN = 0; setListenUI(true, '收音中…'); }
      return;
    }
    var s = L.seg;
    s.chunks.push(f); s.n += f.length;
    if (lv.echo) s.echo = true;
    if (loud) { s.voice += ms; s.silence = 0; } else s.silence += ms;
    if (s.silence >= VAD_SILENCE_MS || s.n / rate * 1000 >= VAD_MAX_MS) {
      L.seg = null;
      setListenUI(true);
      if (s.voice >= VAD_MIN_VOICE_MS) sendAudio(toPcm(s.chunks), rate, true, s.echo);   // 持續聆聽一律自動送出；echo＝錄音時笨笨有在講話
    }
  }
  function downsample16k(pcm, rate) {                   // 瀏覽器強制 48 kHz 時先在前端降到 16 kHz，減少 3 倍 WebSocket 傳輸量
    if (rate <= 16000 || !pcm.length) return { pcm: pcm, rate: rate };
    var ratio = rate / 16000, n = Math.max(1, Math.round(pcm.length / ratio)), out = new Int16Array(n);
    for (var i = 0; i < n; i++) {
      var s0 = Math.floor(i * ratio), s1 = Math.min(pcm.length, Math.floor((i + 1) * ratio)), acc = 0, cnt = 0;
      for (var j = s0; j < s1; j++) { acc += pcm[j]; cnt++; }
      out[i] = cnt ? Math.round(acc / cnt) : pcm[Math.min(pcm.length - 1, s0)];
    }
    return { pcm: out, rate: 16000 };
  }
  function wavBase64(pcm, rate) {
    var ds = downsample16k(pcm, rate); pcm = ds.pcm; rate = ds.rate;
    var buf = new ArrayBuffer(44 + pcm.length * 2), v = new DataView(buf);
    function str(off, t) { for (var k = 0; k < t.length; k++) v.setUint8(off + k, t.charCodeAt(k)); }
    str(0, 'RIFF'); v.setUint32(4, 36 + pcm.length * 2, true); str(8, 'WAVE'); str(12, 'fmt ');
    v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, rate, true);
    v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
    str(36, 'data'); v.setUint32(40, pcm.length * 2, true);
    for (var k = 0; k < pcm.length; k++) v.setInt16(44 + k * 2, pcm[k], true);
    var bytes = new Uint8Array(buf), bin = '';
    for (var j = 0; j < bytes.length; j += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(j, j + 0x8000));
    return btoa(bin);
  }
  function sendAudio(pcm, rate, forceAuto, echo) {
    var box = q('.bendan-audio input'); if (!box) return;
    var auto = q('.bd-autosend');
    var msg = { wav: wavBase64(pcm, rate), auto: !!forceAuto || !auto || auto.checked, id: Date.now() };
    if (echo !== undefined) msg.echo = !!echo;          // 持續聆聽才知道：false＝錄音時笨笨沒講話，Python 就不做回音文字過濾
    box.value = JSON.stringify(msg);
    box.dispatchEvent(new Event('change', { bubbles: true }));
  }
  // 測試用：不用麥克風，直接把一段聲音（Float32Array、取樣率）送進辨識流程
  root.__bendanSendAudio = function (floats, rate) {
    var pcm = new Int16Array(floats.length);
    for (var k = 0; k < floats.length; k++) { var v = Math.max(-1, Math.min(1, floats[k])); pcm[k] = v < 0 ? v * 32768 : v * 32767; }
    sendAudio(pcm, rate || 16000);
  };
  root.__bendanMic = { listening: function () { return listen.on; }, stop: contStop,
                       level: function () { var now = Date.now(); return { floor: gate.floor(now), thr: gate.noiseThr(now), kEnv: gate.k('env'), kFlat: gate.k('flat') }; } };
  root.addEventListener('pointerdown', function (e) {
    var b = e.target.closest('[data-act=mic]');
    if (!b || micMode() !== 'whisper') return;
    e.preventDefault();
    if (recState) return;
    if (listen.on) { contStop(); return; }              // 持續聆聽中 → 點一下關掉
    if (!canRecord()) { toast(MIC_HELP, 0); return; }
    try { b.setPointerCapture(e.pointerId); } catch (err) { /* 舊瀏覽器 */ }
    pressing = true; pressT = Date.now();
    var id = ++pressN;
    clearTimeout(pressTimer);
    pressTimer = setTimeout(function () { if (pressing && id === pressN) stopTTS(); }, HOLD_MS);   // 按住講話：笨笨先閉嘴
    recStart(b, id);
  });
  root.addEventListener('pointerup', function () {
    if (!pressing) return;
    pressing = false; clearTimeout(pressTimer);
    if (Date.now() - pressT < HOLD_MS) { pressN++; recAbort(); contStart(); }   // 只點一下 → 持續聆聽
    else recStop(q('.bd-mic'));
  });
  root.addEventListener('pointercancel', function () {
    if (!pressing) return;
    pressing = false; clearTimeout(pressTimer); pressN++; recAbort();
  });
  // ---- 瀏覽器的語音辨識（沒有 Whisper 時）：continuous，每一句辨識完就送出；斷掉了自己重新開始 ----
  function mic(btn) {
    if (listen.on) { contStop(); return; }
    var R = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!R || !window.isSecureContext) { toast(MIC_HELP, 0); return; }
    contBegin('browser');
    monitorStart();
    browserRun();
  }
  async function monitorStart() {                       // 瀏覽器辨識自己開麥克風拿不到音量；另外開一路只量音量，給回音模型判斷是不是主人在講
    if (!canRecord()) return;
    var m = await openMic(2048);
    if (!m) return;
    if (!listen.on || listen.mode !== 'browser' || listen.mic) { closeMic(m); return; }
    listen.mic = m;
    m.node.onaudioprocess = function (e) { var d = e.inputBuffer.getChannelData(0); micLevel(frameRms(d), d.length / m.rate * 1000); };
  }
  function heardOk(text, t0) {                          // 瀏覽器辨識到的一句話要不要收
    if (!listen.mic) {                                  // 沒有量音量的那一路：退回舊做法（系統語音講話時不收、音檔講話時看文字像不像台詞）
      var recent = ttsPlaying() || Date.now() - Math.max(tts.audioEnd || 0, tts.end || 0) < 1500;
      return !ttsBusy() && !(recent && isEchoText(text));
    }
    var h = gate.since(t0);
    if (!h.echo) return true;                           // 這段時間笨笨沒講話 → 一定是主人
    return h.userMs >= BARGE_MS && !isEchoText(text);   // 笨笨在講：要量到主人的聲音蓋過回音，而且字不像笨笨的台詞
  }
  function browserRun() {
    if (!listen.on || listen.mode !== 'browser' || rec) return;
    var R = window.SpeechRecognition || window.webkitSpeechRecognition;
    var r = new R(), sent = {}, committed = false;      // sent[k]：第 k 個結果已經處理過；committed：靜默超時已搶先送出
    r.lang = 'zh-TW'; r.interimResults = true; r.continuous = true;
    rec = r; listen.lastAt = Date.now();
    r.onstart = function () { listen.lastAt = Date.now(); };
    r.onresult = function (ev) {
      if (committed) return;
      listen.fails = 0; listen.lastAt = Date.now();
      if (!listen.uttAt) listen.uttAt = Date.now() - 2000;   // 這句大約從哪時開始講（辨識結果會晚到，多抓 2 秒）
      var interim = '', gotFinal = false, t0 = listen.uttAt;
      for (var k = ev.resultIndex; k < ev.results.length; k++) {
        var res = ev.results[k], t = res[0].transcript;
        if (!res.isFinal) { interim += t; continue; }
        if (sent[k]) continue;
        sent[k] = true; gotFinal = true;
        var tt = t.trim();
        if (!tt || !heardOk(tt, t0)) continue;         // 笨笨自己的回音：丟掉（不會打斷笨笨）
        if (ttsPlaying()) stopTTS();                    // 主人插話 → 笨笨閉嘴
        send(tt);
      }
      if (gotFinal || !interim.trim()) {
        if (gotFinal) listen.uttAt = 0;
        clearTimeout(listen.interimTimer); listen.interimTimer = null; listen.interimText = '';
      } else if (interim.trim() !== listen.interimText) {
        listen.interimText = interim.trim();
        clearTimeout(listen.interimTimer);
        listen.interimTimer = setTimeout(function () {
          listen.interimTimer = null;
          var text = listen.interimText.trim();
          listen.interimText = '';
          if (!listen.on || rec !== r || committed || !text) return;
          var ok = heardOk(text, listen.uttAt || Date.now() - 4000);
          listen.uttAt = 0;
          if (!ok) { try { r.stop(); } catch (err) { } return; }
          committed = true;
          if (ttsPlaying()) stopTTS();
          send(text, 'voice');
          setListenUI(true);
          try { r.stop(); } catch (err) { }            // 讓瀏覽器重開下一輪，避免晚到的 isFinal 重複送
        }, INTERIM_COMMIT_MS);
      }
      if (listen.on) setListenUI(true, interim);
    };
    r.onerror = function (ev) {
      if (ev.error === 'not-allowed' || ev.error === 'service-not-allowed') { contStop(); toast(MIC_HELP, 0); return; }
      if (ev.error !== 'no-speech' && ev.error !== 'aborted') {
        if (++listen.fails >= 5) { contStop(); toast('🎤 語音辨識一直出錯（' + ev.error + '），先關掉了。', 8000); }
        else toast('🎤 語音辨識錯誤：' + ev.error, 3000);
      }
    };
    r.onend = function () {
      clearTimeout(listen.interimTimer); listen.interimTimer = null; listen.interimText = '';
      if (rec === r) rec = null;
      if (listen.on && listen.mode === 'browser') setTimeout(browserRun, 300);   // 還開著 → 重新開始聽
    };
    try { r.start(); } catch (err) {
      rec = null;
      if (err && err.name === 'InvalidStateError' && listen.on) { setTimeout(browserRun, 500); return; }
      contStop(); toast(MIC_HELP, 0);
    }
  }

  // ===== v7：笨笨連續移動（每移動一格或轉 90 度＝30 幀）=====
  // 遊戲邏輯還是格子（房間、灰塵、碰撞都用格子算，LLM 也用格子描述），但畫面上的笨笨由前端自己畫：
  // Python 每個 tick 送來「笨笨現在在哪一格、面向哪」，這裡把上一格 → 這一格切成 30 個畫格播放，
  // 效果等於把地圖放大 30 倍、笨笨每幀走 1/30 格（3D 場景 scene3d.js 用這個 Motion）。
  var FRAMES = 30;
  function Motion() {
    var cur = null, q = [], seg = null, lastT = 0, ema = 0;
    function tail() { return q.length ? q[q.length - 1] : (seg ? seg.to : cur); }
    return {
      push: function (x, y, r, tickMs, now) {
        var t = tail();
        if (!t) { cur = { x: x, y: y, r: r }; lastT = now; return; }
        r = t.r + Math.atan2(Math.sin(r - t.r), Math.cos(r - t.r));          // 轉最近的方向
        if (Math.abs(x - t.x) + Math.abs(y - t.y) + Math.abs(r - t.r) < 1e-6) return;
        var gap = now - lastT; lastT = now;
        gap = Math.min(Math.max(gap, tickMs * 0.6), tickMs * 1.6);
        ema = ema ? ema * 0.7 + gap * 0.3 : tickMs;                           // 跟著實際的更新節奏走，才不會走走停停
        var d = Math.abs(x - t.x) + Math.abs(y - t.y);
        if (d > 3) { q = []; seg = null; cur = { x: x, y: y, r: r }; return; } // 換關、重來：直接跳過去
        q.push({ x: x, y: y, r: r, dur: ema * Math.max(1, d) });
      },
      at: function (now) {
        if (!cur) return null;
        if (!seg && q.length) seg = { from: cur, to: q.shift(), t0: now };
        while (seg) {
          var dur = seg.to.dur * (q.length > 1 ? 0.6 : 1);                  // 落後太多就走快一點追上
          var k = Math.min(1, (now - seg.t0) / dur);
          k = Math.floor(k * FRAMES + 1e-6) / FRAMES;                         // 一格切成 30 幀
          var f = seg.from, t = seg.to;
          cur = { x: f.x + (t.x - f.x) * k, y: f.y + (t.y - f.y) * k, r: f.r + (t.r - f.r) * k };
          if (k < 1) break;
          var end = seg.t0 + dur;
          seg = q.length ? { from: cur, to: q.shift(), t0: Math.max(end, now - 40) } : null;
          if (seg && seg.t0 > now) break;
        }
        return cur;
      },
      moving: function () { return !!seg || q.length > 0; },
      jump: function (x, y, r) { q = []; seg = null; cur = { x: x, y: y, r: r }; lastT = Date.now(); }   // 瞬間移動（掉洞後被撈回充電座）
    };
  }

  // 笨笨的即時狀態（隱藏的 .bd-botjs）：朗讀笨笨的話、音效開關。畫面上的笨笨由 3D 場景畫（scene3d.js）
  var bot = { st: null, raw: '' };
  function botSync() {
    var el = q('.bd-botjs');
    if (el && el.textContent !== bot.raw) {
      bot.raw = el.textContent;
      try { bot.st = JSON.parse(bot.raw); speakLine(bot.st); } catch (err) { }
    }
    ttsSync();
  }

  // ===== v7＋v10.2：🔊 笨笨說話（優先走後端音檔 <audio> 讓 Chrome AEC 直接消回音、支援插話；沒裝時退回瀏覽器語音）=====
  var tts = { n: -1, voice: null, end: 0, start: 0, maxMs: 8000, cur: null,
              audio: null, audioPlaying: false, audioEnd: 0, env: null, audioN: -1, spoken: '', spokenAt: 0, mode: 'speech', raw: '' };
  var EMO_VOICE = { '開心': [1.45, 1.1], '得意': [1.35, 1.05], '生氣': [0.85, 1.25], '委屈': [1.25, 0.9],
                    '害怕': [1.6, 1.3], '普通': [1.2, 1.05] };       // [音高, 語速]：跟著笨笨的情緒變
  function pickVoice() {
    var S = window.speechSynthesis, vs = (S && S.getVoices()) || [];
    function find(lang, name) {
      for (var i = 0; i < vs.length; i++) if (lang.test(vs[i].lang) && (!name || name.test(vs[i].name))) return vs[i];
      return null;
    }
    return find(/zh[-_]TW/i, /Google/) || find(/zh[-_]TW/i, /Meijia|美佳/) || find(/zh[-_]TW/i) || find(/^zh/i);
  }
  if (window.speechSynthesis) window.speechSynthesis.onvoiceschanged = function () { tts.voice = pickVoice(); };
  function speakBrowser(text, emo) {
    var S = window.speechSynthesis;
    if (!S || !text) return;
    var u = new SpeechSynthesisUtterance(text);
    u.lang = 'zh-TW';
    tts.voice = tts.voice || pickVoice();
    if (tts.voice) u.voice = tts.voice;
    var pv = EMO_VOICE[emo] || EMO_VOICE['普通'];
    u.pitch = pv[0]; u.rate = pv[1];
    u.onend = u.onerror = function () { tts.end = Date.now(); };   // 🎤 持續聆聽：講完 400 ms 內也不收音
    tts.cur = u;                                 // 留住參考，避免 Chrome GC 把 utterance 收掉導致 onend 永遠不來
    tts.start = Date.now();
    tts.maxMs = Math.max(4000, Math.min(10000, text.length * 350));
    S.cancel();                                  // 只唸最新的一句
    S.speak(u);
  }
  function ttsSync() {                           // 播放後端合成的 <audio> 音檔（走瀏覽器混音器，WebRTC AEC 可直接抵銷回音）
    var el = q('.bd-ttsjs');
    if (!el || el.textContent === tts.raw) return;
    tts.raw = el.textContent;
    var d;
    try { d = JSON.parse(tts.raw); } catch (err) { return; }
    if (!d || d.n === tts.audioN) return;
    tts.audioN = d.n;
    if (!bot.st || !bot.st.tts || (tts.n > 0 && d.n < tts.n)) return;
    tts.spoken = d.text || tts.spoken;
    if (!d.b64) { if (d.fallback && d.text) speakBrowser(d.text, d.emo); return; }
    stopTTS();
    var a = new Audio('data:' + (d.mime || 'audio/mpeg') + ';base64,' + d.b64);
    tts.audio = a;
    tts.audioPlaying = true;
    tts.spokenAt = Date.now();
    tts.env = null; echoEnvelope(d.b64, a);       // 回音模型照這段音檔的音量曲線預估回音（解碼好之前先用 flat）
    a.onended = a.onerror = function () {
      if (tts.audio === a) { tts.audioPlaying = false; tts.spokenAt = tts.audioEnd = Date.now(); }
    };
    try {
      var p = a.play();
      if (p && p.catch) p.catch(function () { if (tts.audio === a) { tts.audioPlaying = false; tts.audioEnd = Date.now(); } });
    } catch (err) { tts.audioPlaying = false; tts.audioEnd = Date.now(); }
  }
  function speakLine(s) {
    tts.mode = s.ttsMode || 'speech';
    if (!s.tts) { if (tts.n !== -1) stopTTS(); tts.n = s.sayN; return; }
    if (s.sayN === tts.n) return;
    var first = tts.n === -1;
    tts.n = s.sayN;
    if (first) return;                           // 剛打開遊戲那一句不唸（瀏覽器規定要先有互動）
    var text = String(s.say || '').replace(/[（(][^）)]*[）)]/g, '')
      .replace(/[\u{1F000}-\u{1FAFF}\u{2190}-\u{2BFF}\u{FE0F}\u{200D}]/gu, '').trim();
    if (!text) return;
    tts.spoken = text;
    if (tts.mode === 'audio') return;            // 音檔模式交由 ttsSync() 播 <audio>，不觸發系統 speechSynthesis
    speakBrowser(text, s.sayEmo);
  }
  new MutationObserver(botSync).observe(root, { subtree: true, childList: true, characterData: true });
  botSync();

/*SCENE3D*/
/*TITLE3D*/
})();
"""


def _js_code():
    """遊戲前端的完整 JS：GAME_JS 裡面接上 3D 遊戲畫面（scene3d.js）和主畫面封面（title3d.js）。"""
    return ("var MIC_HELP = " + json.dumps(MIC_HELP) + ";\nvar THREE_BASE = " + json.dumps(THREE_BASE) + ";\n"
            + GAME_JS.replace("/*SCENE3D*/", SCENE3D_JS).replace("/*TITLE3D*/", TITLE3D_JS))


def _js_loader():
    handler = "new Function('el', " + json.dumps(_js_code()) + ")(this)"
    return (f"<style>{GAME_CSS}</style><div class='bd-toast'></div>"
            "<button class='bd-showui' data-act='showui' title='恢復介面（快捷鍵 H）'>👁️ 顯示介面 (H)</button>"
            f"<img src='data:,' alt='' style='display:none' onerror=\"{html.escape(handler, quote=True)}\">")


def mic_html(stt_label=""):
    """🎤 按鈕。有 Whisper 時 data-stt="whisper"（按住說話），否則用瀏覽器的語音辨識（課程伺服器是 http，會提示改用電腦聽寫）。"""
    if stt_label:
        mode, tip = "whisper", f"點一下＝持續聆聽（再點一下關閉）、按住＝講一句（放開送出）｜{stt_label}"
    else:
        mode, tip = ("browser", "點一下＝持續聆聽（再點一下關閉）。這台電腦沒有 Whisper，改用瀏覽器的語音辨識。"
                     "課程伺服器是 http，瀏覽器不給麥克風：請用電腦內建聽寫（Mac 按兩下 fn、Windows 按 Win+H）")
    return (f"<span class='bd-micwrap'><button class='bd-mic' data-act='mic' data-stt='{mode}' "
            f"title='{html.escape(tip, quote=True)}'>🎤</button><span class='bd-listen'>聆聽中</span></span>")


MIC_HTML = mic_html()
CLOSE_POPUP = ("<img src='data:,' alt='' style='display:none' onerror=\"var r=this.closest('.bendan-game');"
               "if(r&&r.classList.contains('bendan-popped'))window.close();\">")
INPUT_HINT = "跟笨笨說話，按 Enter 送出（Win+H / fn 兩下語音聽寫）"


class WidgetGame:
    def __init__(self, level=0, mode="silly", tick=0.5, feedback_rounds=1, progress=None, seed=None, view="3d",
                 stt=None, tts=True, tts_backend=None):
        import ipywidgets as W
        self.W = W
        self.progress = progress or Progress()
        self.session = Session(level, mode, feedback_rounds, progress=self.progress, seed=seed)
        self.session.view = view
        self.tick_s = tick
        self.say_n = 0                              # 笨笨講了第幾句（前端看到變了就唸出來）
        self.tts_backend = tts_backend              # 後端音檔 TTS（bendan.voice.tts）；None＝退回瀏覽器 speechSynthesis
        self._tts_lock = threading.Lock()
        self._tts_spoken = ""
        self._tts_spoken_at = 0.0
        self.last_tts_ms = 0.0
        self._talk(self.session.game.cfg["intro"])
        self.events = deque(maxlen=8)
        self.future, self.future_info = None, None
        self.dirty = True
        self.cat_memes = CatMemeTracker()           # 3D 演出（貓迷因、後室、brainrot）的跨回合狀態
        self._busy_ui = False
        self._filling = False
        self.closed = False
        self.stt = stt                              # 語音辨識後端（bendan.voice）；None＝用瀏覽器的語音辨識
        self.stt_future = None
        self.stt_pending = None                     # 聽寫中又來一段（持續聆聽）：排隊最多 1 段，新的蓋掉舊的
        self._stt_lock = threading.Lock()
        self._pending_cmd = None                    # LLM 還在想上一句時又來新指令（例如連續語音）：排隊最多 1 句，想完立刻執行
        self._cmd_lock = threading.Lock()
        H = lambda cls, value="": self._html(cls, value)   # noqa: E731

        self.js = W.HTML(_js_loader())
        self.launch = H("bd-launch", LAUNCH_HTML)
        # ---- 主畫面 ----
        self.cover = H("bd-coverbox", cover_html())
        self.btn_play = self._pill("🎮 遊戲", "main", "開始玩選好的關卡（關卡、模型在 ⚙️ 設定）")
        self.btn_test = self._pill("🧪 測試", "sub", "讓三個模型自己跑同一套題目，比較 AI 的能力", toggle=True)
        self.btn_settings = self._pill("⚙️ 設定", "sub", "選關、選模型、畫質、聲音", toggle=True)
        self.btn_quit = self._pill("結束", "sub", "關掉遊戲")
        for btn, (who, _face, _line) in zip((self.btn_play, self.btn_test, self.btn_settings, self.btn_quit), CUTIN):
            btn.add_class(f"bd-cut-{who}")            # 前端（title3d.js）看這個 class 決定角色插入的台詞，按 play 播轉場
        self.btn_start = self.btn_play                # 舊名字（測試、Notebook 範例用）
        self.dd_level = W.Dropdown(options=self._level_options(), value=level, description="🗺️ 關卡",
                                   style={"description_width": "64px"}, layout=W.Layout(width="100%"))
        self.level_info = W.HTML()
        self.course = llm.on_course_server() and not llm.STATE.use_fake      # 課程伺服器：三個模型可以選
        if self.course and llm.STATE.model not in llm.COURSE_MODELS:
            llm.set_model("qwen2.5:7b")
        opts = ([(label, key) for key, label in llm.COURSE_MODELS.items()] if self.course
                else [(llm.model_name(), llm.STATE.model)])
        self.model_pick = W.ToggleButtons(options=opts, value=llm.STATE.model if self.course else opts[0][1],
                                          tooltips=[o[1] for o in opts], style={"button_width": "auto"},
                                          disabled=not self.course)
        self.model_pick.add_class("bd-modelpick")
        self.tb_tts = W.ToggleButton(value=tts, description="🔊 笨笨說話、音效", tooltip="用瀏覽器語音唸出笨笨的回答，加上音效",
                                     layout=W.Layout(width="auto"))
        self.tb_tts.add_class("bd-ttsbtn")
        self.settings_panel = W.VBox([
            H("", "<h3>⚙️ 設定</h3>"), self.dd_level, self.level_info,
            H("", "<div class='bd-setrow'><span class='bd-setlabel'>🧠 笨笨的大腦</span></div>"), self.model_pick,
            H("", QUALITY_HTML), self.tb_tts])
        self.btn_bench = self.btn_test                # 舊名字：📊 模型跑分 → 🧪 測試
        self.test_run, self.test_shown = None, None
        self.dd_test_scope = W.Dropdown(options=[("完整：第 0–10 關（約 5–10 分鐘）", "full"),
                                                 ("快速：第 0–4 關（約 2–4 分鐘）", "quick")], value="full")
        self.btn_test_run = W.Button(description="▶ 開始測試", button_style="success", tooltip="三個模型同時在背景跑同一套題目")
        self.btn_test_stop = W.Button(description="⏹ 停止", tooltip="做完手上這一題就停", disabled=True)
        self.dd_test_hist = W.Dropdown(options=[], description="📂 紀錄", style={"description_width": "52px"},
                                       layout=W.Layout(width="100%"))
        self.bench_panel = W.HTML()                   # 進度或結果（舊名字沿用）
        models = "、".join(testmode.label_of(m) for m in testmode.default_models())
        self.test_panel = W.VBox([
            H("", "<h3>🧪 測試模式</h3><div class='bd-muted'>讓 AI 模型自己跑同一套題目（純能力：正經人設、沒有恍神、"
                  f"沒有突發事件、護欄關閉），比較照做率、任務完成率、守規則率。模型：{html.escape(models)}。</div>"),
            W.HBox([self.dd_test_scope, self.btn_test_run, self.btn_test_stop]), self.dd_test_hist, self.bench_panel])
        menucol = W.VBox([self.btn_play, self.btn_test, self.btn_settings, self.btn_quit])
        self.title_screen = W.Box([self.cover, menucol, self.settings_panel, self.test_panel])
        # ---- 遊戲畫面 ----
        self.board = H("bd-statew")                              # 3D 世界狀態：會動的部分（隱藏的小 JSON，每次重畫）
        self.board_static = H("bd-statew")                       # 3D 世界狀態：地圖、牆、家具（一關只送一次）
        self._static_key = None
        self.board3d = H("bd-3dwrap", "<div class='bd-3dhost'></div>")   # Three.js 畫在這裡，佔滿整個畫面
        from ..render.assets3d import assets_html
        self.assets3d = W.HTML(assets_html(), layout=W.Layout(display="none"))   # 3D 素材包（家具、寵物），一開始就送
        self.head = H("bd-hudw")                                 # 左上：返回、關卡名稱
        self.status = H("bd-statusw")                            # 右上：受損、步數、灰塵
        self.menu = H("bd-menuw", menu_html(tts))                # 右上：⚙️ 選單
        self.bubble = H("bd-dlgw")                               # 下方：笨笨最後一句話
        self.side = H("bd-logw")                                 # 📜 紀錄（預設收起來）
        self.result = H("bd-resultw")                            # 結算卡片
        self.extra = H("bd-extraw")                              # 成就／說明、斜線指令的輸出
        self.result.layout.display = self.extra.layout.display = "none"
        self.cmd = W.Text(placeholder=INPUT_HINT, continuous_update=False)
        self.btn_send = W.Button(description="➤", tooltip="送出（Enter）")
        self.mic = W.HTML(mic_html(getattr(stt, "label", "") if stt else ""))
        self.btn_stop = W.Button(description="✋ 停", button_style="danger", tooltip="緊急煞車（鍵盤 Esc 也可以）")
        inputbar = W.HBox([self.cmd, self.btn_send, self.mic, self.btn_stop])
        self.game_screen = W.Box([self.board_static, self.board, self.board3d, self.head, self.status, self.bubble, inputbar,
                                  self.side, self.result, self.extra, self.menu])
        self.stage = W.Box([self.title_screen, self.game_screen])
        # ---- 隱藏的通道 ----
        self.audio_in = W.Text(continuous_update=False, layout=W.Layout(display="none"))   # 瀏覽器錄音 → Python
        self.act_in = W.Text(continuous_update=False, layout=W.Layout(display="none"))     # HTML 按鈕 → Python
        self.botw = W.HTML(layout=W.Layout(display="none"))     # 笨笨的即時狀態（前端連續移動＋朗讀用）
        self.ttsw = W.HTML(layout=W.Layout(display="none"))     # 後端音檔 TTS 通道（只有新台詞合成完才更新一次）

        for w, cls in ((self.cmd, "bendan-cmd"), (self.audio_in, "bendan-audio"), (self.act_in, "bendan-act"),
                       (self.btn_send, "bendan-send"), (self.btn_stop, "bendan-stop"), (inputbar, "bd-inputbar"),
                       (menucol, "bd-menucol"), (self.settings_panel, "bd-panel"), (self.test_panel, "bd-panel"),
                       (self.test_panel, "bd-panel-wide"), (self.test_panel.children[1], "bd-testctl"),
                       (self.btn_test_run, "bd-testbtn"), (self.btn_test_stop, "bd-testbtn"),
                       (self.title_screen, "bd-titlescreen"), (self.game_screen, "bd-gamescreen"),
                       (self.stage, "bendan-stage")):
            w.add_class(cls)
        self.settings_panel.layout.display = self.test_panel.layout.display = "none"

        self.audio_in.observe(self._on_audio, names="value")
        self.act_in.observe(self._on_act, names="value")
        self.cmd.observe(self._on_cmd, names="value")
        self.btn_send.on_click(lambda _: self._take_input())
        self.btn_stop.on_click(self._on_stop)
        self.dd_level.observe(self._on_level, names="value")
        self.btn_play.on_click(self._on_start)
        self.btn_test.observe(self._on_test, names="value")
        self.btn_settings.observe(self._on_settings, names="value")
        self.btn_test_run.on_click(self._on_test_run)
        self.btn_test_stop.on_click(lambda _: self.test_run and self.test_run.stop())
        self.dd_test_hist.observe(self._on_test_hist, names="value")
        self.btn_quit.on_click(lambda _: self.quit())
        self.model_pick.observe(self._on_model, names="value")
        self.tb_tts.observe(self._on_tts, names="value")

        self.box = W.VBox([self.js, self.launch, self.stage, self.audio_in, self.act_in, self.assets3d, self.botw, self.ttsw])
        self.box.add_class("bendan-game")
        self._controls = [self.cmd, self.btn_send, self.btn_stop, self.dd_level, self.tb_tts, self.btn_play,
                          self.btn_test, self.btn_settings, self.btn_quit, self.model_pick]
        self._show_title(True)
        self.alive = threading.Event()
        self.alive.set()
        self._wake = threading.Event()        # v10：模型回覆（或串流的 say）一到就叫醒背景迴圈，不用等下一個 tick
        self._render(force=True)
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _html(self, cls, value=""):
        w = self.W.HTML(value)
        if cls:
            w.add_class(cls)
        return w

    def _pill(self, text, kind, tip, toggle=False):
        """主畫面的 Persona 風按鈕：kind＝main（紅底，主要動作）或 sub（黑底紅色斜切色塊）。"""
        W = self.W
        w = (W.ToggleButton if toggle else W.Button)(description=text, tooltip=tip)
        w.add_class("bd-pill")
        w.add_class(f"bd-pill-{kind}")
        return w

    def _talk(self, text):
        """笨笨說的話：顯示在對話框；開著 🔊 時前端也會用語音唸出來（系統訊息用 self.say，不會唸）。"""
        self.say = text
        self.say_n += 1
        gen = self.say_n
        tb = getattr(self, "tb_tts", None)
        if gen > 1 and tb is not None and bool(tb.value):
            with self._tts_lock:                    # 記下笨笨唸的台詞：語音辨識回來時拿來擋回音（瀏覽器語音模式也要）
                self._tts_spoken = text
                self._tts_spoken_at = time.time()
            if self.tts_backend is not None:
                TTS_EXECUTOR.submit(self._synth_and_push, gen, text, self.session.emotion or "普通")

    def _synth_and_push(self, gen, text, emotion):
        """背景合成音檔 TTS 並寫入隱藏的 self.ttsw，供前端 <audio> 播放（讓 Chrome AEC 消除回音）。"""
        from ..voice.tts import synthesize
        res = synthesize(text, emotion=emotion, backend=self.tts_backend)
        with self._tts_lock:
            if gen != self.say_n or not self.alive.is_set():
                return
            self.last_tts_ms = res.latency_ms
            if res.text:
                self._tts_spoken = res.text
                self._tts_spoken_at = time.time()
            payload = {
                "n": gen,
                "mime": res.mime,
                "b64": res.audio_b64,
                "text": res.text,
                "emo": emotion,
                "ms": round(res.latency_ms, 1),
                "cached": res.cached,
                "fallback": bool(res.error and not res.audio_b64),
            }
            data = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
            self.ttsw.value = f"<script type='application/json' class='bd-ttsjs'>{data}</script>"
        self._wake_up()

    def _bot_html(self):
        """笨笨的即時狀態（小小的 JSON）：前端用它畫連續移動（每格 30 幀）和朗讀笨笨說的話。"""
        s, g = self.session, self.session.game
        st = {"x": g.pos[0], "y": g.pos[1], "f": g.facing, "tick": self.tick_s,
              "lid": lid_color(None, s.emotion if s.mode == "silly" else None), "emo": EMOTION_ICON.get(s.emotion, ""),
              "think": self.future is not None, "low": g.has_battery and g.battery_pct < 25, "vac": g.vacuum, "drv": g.driving,
              "sayN": self.say_n, "say": self.say, "sayEmo": s.emotion or "普通", "tts": bool(self.tb_tts.value),
              "ttsMode": "audio" if self.tts_backend is not None else "speech",
              # 🎬 錄影的字幕和檔名用：最近一句主人的指令、關卡名稱
              "cmdN": s.history[-1]["no"] if s.history else 0, "cmd": s.history[-1]["cmd"] if s.history else "",
              "lv": level_title(g.level_id)}
        data = json.dumps(st, ensure_ascii=False).replace("</", "<\\/")
        return f"<script type='application/json' class='bd-botjs'>{data}</script>"

    def _level_options(self):
        opts = []
        for lid in CAMPAIGN + ["daily"]:
            lock = "" if self.progress.is_unlocked(lid) else "🔒 "
            stars = stars_text(self.progress.stars(lid)) if self.progress.level(lid).get("clears") else ""
            opts.append((f"{lock}{level_title(lid)} {stars}", lid))
        return opts

    def _head_html(self):
        """左上角：⬅ 返回、關卡名稱（＋最佳星數）、模型。結束遊戲時順便關掉獨立視窗。"""
        g = self.session.game
        best = self.progress.stars(g.level_id) if self.progress.level(g.level_id).get("clears") else 0
        best = f" <span title='最佳紀錄'>{stars_text(best)}</span>" if best else ""
        model = html.escape(llm.model_name() if llm.STATE.use_fake else llm.COURSE_MODELS.get(llm.STATE.model, llm.model_name()))
        closer = CLOSE_POPUP if self.closed else ""
        return ("<div class='bd-hud'><button class='bd-chip bd-chipbtn' data-act='back' title='回主畫面'>⬅ 返回</button>"
                f"<span class='bd-chip bd-chip-lv'>{html.escape(level_title(g.level_id))}{best}</span>"
                f"<span class='bd-chip bd-chip-sub' title='笨笨的大腦'>🧠 {model}</span></div>{closer}")

    # ---------- 玩家操作 ----------
    def _on_cmd(self, change):
        if change["new"].strip() and not self._filling:
            self._take_input()

    def _on_act(self, change):
        """畫面上的 HTML 按鈕（data-act）與可靠指令通道（cmd）：前端寫進隱藏文字框，這裡分派。"""
        raw = change["new"]
        if not raw:
            return
        self.act_in.value = ""
        try:
            msg = json.loads(raw)
            act = msg.get("a")
        except (ValueError, AttributeError):
            return
        if act == "cmd":
            v = msg.get("v")
            txt = v.get("text", "") if isinstance(v, dict) else str(v or "")
            src = v.get("source", "text") if isinstance(v, dict) else "text"
            if txt.strip():
                self._take_input(txt, source=src)
            return
        handler = {"back": self._on_back, "reset": lambda: self._reset(self.session.game.level_id),
                   "next": self._on_next, "home": self._on_home, "info": self._on_info,
                   "close-extra": self._close_extra, "tts": lambda: setattr(self.tb_tts, "value", not self.tb_tts.value)
                   }.get(act)
        if handler:
            handler()
            self.dirty = True

    # ---------- 🎤 語音 ----------
    def _on_audio(self, change):
        raw = change["new"]
        if not raw:
            return
        self.audio_in.value = ""                    # 清掉，下一段錄音才會再觸發
        try:
            msg = json.loads(raw)
        except ValueError:
            return
        if self.stt is None:
            self.say = "🎤 這台電腦沒有 Whisper：pip install mlx-whisper（Mac）或 faster-whisper，再重新執行這一格。"
            self.dirty = True
            return
        with self._stt_lock:
            if self.stt_future is not None:
                self.stt_pending = msg              # 上一句還在聽寫：這句排在後面（只留最新的一段）
                self.say = "🎧 聽寫中……下一句排隊中"
                self.dirty = True
                return
            self._start_stt(msg)

    def _start_stt(self, msg):
        """開始聽寫一段錄音（呼叫的人要先拿 _stt_lock）。"""
        from ..voice import transcribe
        self.stt_future = STT_EXECUTOR.submit(transcribe, msg["wav"], self.stt)
        # 前端回音模型：True＝錄音時笨笨在講話、False＝沒在講（不可能是回音）、None＝不知道（按住講話、舊版前端）
        self.stt_future.bd_echo = msg.get("echo")
        self.stt_future.add_done_callback(self._wake_up)
        self.stt_auto = bool(msg.get("auto", True))
        self.say = "🎧 聽寫中……"
        self.dirty = True
        self._wake_up()

    def _stt_finished(self):
        """背景迴圈：聽寫完成 → 處理結果，再開始排隊的下一段。"""
        with self._stt_lock:
            fut, self.stt_future = self.stt_future, None
        self._voice_done(fut)
        with self._stt_lock:
            if self.stt_future is None and self.stt_pending is not None:
                msg, self.stt_pending = self.stt_pending, None
                self._start_stt(msg)

    def _voice_done(self, fut):
        """語音辨識完成（在背景迴圈裡呼叫）：送出指令，或放進輸入框讓玩家改。"""
        try:
            tr = fut.result()
        except Exception as exc:   # noqa: BLE001
            self.say = f"🎤 語音辨識出錯：{type(exc).__name__}: {str(exc)[:80]}"
            self.dirty = True
            return
        if not tr.text:
            self.say = f"🎤 {tr.note or '沒聽清楚，再說一次？'}"
            self.dirty = True
            return
        if bool(self.tb_tts.value) and getattr(fut, "bd_echo", None) is not False:
            with self._tts_lock:
                spoken, spoken_at = self._tts_spoken, self._tts_spoken_at
            if spoken and time.time() - spoken_at < 12.0:
                from ..voice.tts import is_echo_transcript
                if is_echo_transcript(tr.text, spoken):
                    return
        text = tr.text + ("！！！" if tr.shout else "")    # 用吼的 → 語氣分析會判成「大吼」
        self.events.append(E("voice", f"🎤 聽到：「{text}」（{tr.seconds:.1f} 秒錄音，辨識 {tr.latency:.1f} 秒）"))
        if tr.shout:
            self.events.append(E("shout", "📢 你用吼的！笨笨嚇了一跳。"))
        if self.stt_auto:
            self._take_input(text, source="voice")
        else:
            self._filling = True
            try:
                self.cmd.value = text
            finally:
                self._filling = False
            self.say = "🎤 聽到了，確認一下再按 Enter 送出。"
        self.dirty = True

    def _take_input(self, text=None, source="text"):
        text = (self.cmd.value if text is None else text).strip()
        self.cmd.value = ""
        if not text:
            return
        if LEVEL_CMD_RE.match(text):
            self.say = "遊戲中不能換關：按左上「⬅ 返回」回主畫面選關。"
            self.dirty = True
            return
        slash = handle_slash(self.session, text)
        if slash is not None:
            if slash.get("changed"):
                self._after_level_change()
            self._show_extra(slash.get("html", ""))
            self.say = slash["say"]
            self.dirty = True
            return
        if STOP_RE.fullmatch(text):
            # 保底：「停」就算模型還在想上一句也要立刻生效，不能被 future 卡住
            with self._cmd_lock:
                self._pending_cmd = None
                if self.future_info:
                    self.future_info["discard"] = True
                self.future = self.future_info = None
            self.events.extend(self.session.stop(text, source=source))
            self._talk("收到！緊急煞車！")
            self.dirty = True
            self._wake_up()
            return
        with self._cmd_lock:
            if self.future is not None:
                if self.future_info and self.future_info.get("kind") == "feedback":
                    # 自動回饋不該擋住玩家的新指令：直接捨棄並立刻處理這一句
                    self.future_info["discard"] = True
                    self.future = self.future_info = None
                else:
                    # 連續給指令（特別是語音）時不要直接丟掉、也不要用 _talk() 講話蓋掉麥克風
                    self._pending_cmd = (text, source)
                    self.say = f"📝 收到「{text}」，等上一句想完馬上做…"
                    self.dirty = True
                    self._wake_up()
                    return
        pre = self.session.preprocess(text, source=source)
        self.events.extend(pre["events"])
        if pre["handled"]:
            self._talk(pre["say"])
        else:
            info = {"command": text, "kind": "command", "depth": 0, "t0": time.perf_counter()}
            fut = EXECUTOR.submit(self.session.think, text, None, pre["refuse"],
                                  on_say=functools.partial(self._early_say, info))
            with self._cmd_lock:
                self.future = fut
                self.future_info = info
            fut.add_done_callback(self._wake_up)
        self.dirty = True
        self._wake_up()

    def _on_stop(self, _):
        with self._cmd_lock:
            self._pending_cmd = None
            if self.future_info:
                self.future_info["discard"] = True    # 正在想的那句也不要了
            self.future = self.future_info = None
        with self._stt_lock:
            self.stt_pending = None
        self.events.extend(self.session.stop())
        self._talk("收到！緊急煞車！")
        self.dirty = True
        self._wake_up()

    def _on_home(self, _=None):
        self.events.extend(self.session.local_plan([{"op": "return_home"}], "回充"))
        self._talk("好啦，回家充電。")
        self.dirty = True

    def _on_tts(self, change):
        self.menu.value = menu_html(bool(change["new"]))
        self.dirty = True

    def _on_level(self, change):
        """設定面板選關：只是選，按「🎮 遊戲」才真的開始。"""
        if not self._busy_ui:
            self._level_info()

    def _level_info(self):
        from ..world.levels import get_level
        lid = self.dd_level.value
        cfg = get_level(lid)
        if not self.progress.is_unlocked(lid):
            txt = "🔒 還沒解鎖：先把前一關過關吧！"
        else:
            best = self.progress.stars(lid) if self.progress.level(lid).get("clears") else 0
            txt = (f"<b>{html.escape(level_title(lid))}</b> {stars_text(best) if best else ''}<br>"
                   f"{html.escape(cfg.get('new') or cfg.get('intro', ''))}")
        self.level_info.value = f"<div class='bd-li'>{txt}</div>"

    def _on_model(self, change):
        """選模型：之後每一句都交給這個模型（課程伺服器的三個模型）。"""
        if self.course and change["new"] in llm.COURSE_MODELS:
            llm.set_model(change["new"])
        self._level_info()
        self.dirty = True

    def _on_settings(self, change):
        if change["new"]:
            self.btn_test.value = False
        self.settings_panel.layout.display = "flex" if change["new"] else "none"

    def _on_test(self, change):
        if change["new"]:
            self.btn_settings.value = False
            if self.test_run is None:
                self._refresh_test_hist()
                self._show_test_record(self.dd_test_hist.value)
        self.test_panel.layout.display = "flex" if change["new"] else "none"

    # ---------- 🧪 測試模式 ----------
    def _refresh_test_hist(self, select=None):
        recs = testmode.list_records()
        self._filling = True
        try:
            self.dd_test_hist.options = [(label, rid) for rid, label in recs] or [("（還沒有紀錄）", None)]
            self.dd_test_hist.value = select if select else (recs[0][0] if recs else None)
        finally:
            self._filling = False

    def _show_test_record(self, rec_id):
        rec = testmode.load_record(rec_id) if rec_id else None
        self.test_shown = rec_id
        self.bench_panel.value = testmode.result_html(rec)

    def _on_test_hist(self, change):
        if self._filling or self.test_run is not None:
            return
        self._show_test_record(change["new"])

    def _on_test_run(self, _=None):
        if self.test_run is not None:
            return
        levels = testmode.FULL_LEVELS if self.dd_test_scope.value == "full" else testmode.QUICK_LEVELS
        self.test_run = testmode.TestRun(levels=levels).start()
        self.btn_test_run.disabled, self.btn_test_stop.disabled = True, False
        self.dd_test_scope.disabled = self.dd_test_hist.disabled = True
        self.bench_panel.value = testmode.progress_html(self.test_run.snapshot())

    def _test_tick(self):
        """背景迴圈每一圈呼叫：更新進度；跑完就換成結果、存紀錄。"""
        run = self.test_run
        if run is None:
            return
        if run.done and run.record is not None:
            self._refresh_test_hist(select=run.record["id"] if run.path else None)
            self.bench_panel.value = testmode.result_html(run.record)
            self.btn_test_run.disabled, self.btn_test_stop.disabled = False, True
            self.dd_test_scope.disabled = self.dd_test_hist.disabled = False
            self.test_run = None                      # 最後才清掉：_on_test_hist 看到 None 才會換顯示的紀錄
            return
        value = testmode.progress_html(run.snapshot())
        if self.bench_panel.value != value:
            self.bench_panel.value = value

    def _show_title(self, on):
        self.on_title = on
        self.title_screen.layout.display = "flex" if on else "none"
        # 前端的 3D 封面（title3d.js）看這個 class：拿掉就停掉動畫、釋放 WebGL，加回來再建；結束遊戲後不再加回來
        (self.cover.add_class if on and not self.closed else self.cover.remove_class)("bd-cover-live")
        self.game_screen.layout.display = "none" if on else "flex"
        if on:
            self._close_extra()
            if not self.closed:
                for w in (self.btn_play, self.btn_test, self.btn_settings, self.btn_quit):
                    w.disabled = False
                self.btn_settings.value = self.btn_test.value = False
            self._set_dropdown(self.session.game.level_id if not self.session.game.cleared
                               else self.progress.next_level())
            self._level_info()

    def _on_start(self, _=None):
        lid = self.dd_level.value
        if not self.progress.is_unlocked(lid):
            self.btn_settings.value = True
            self.level_info.value = "<div class='bd-li'>🔒 這一關還沒解鎖，先玩前面的關卡！</div>"
            return
        ok, msg = change_level(self.session, lid)          # 每次開始都是新的一局
        if ok:
            self._after_level_change()
            self._talk(msg)
            self.btn_settings.value = self.btn_test.value = False
            self._show_title(False)
        else:
            self.btn_settings.value = True
            self.level_info.value = f"<div class='bd-li'>{html.escape(msg)}</div>"
        self.dirty = True

    def _on_next(self):
        """結算卡片的「▶ 下一關」。"""
        lid = self.session.game.level_id
        if lid in CAMPAIGN and CAMPAIGN.index(lid) + 1 < len(CAMPAIGN):
            nxt = CAMPAIGN[CAMPAIGN.index(lid) + 1]
            if self.progress.is_unlocked(nxt):
                self._reset(nxt)

    def _on_back(self, _=None):
        """⬅ 返回主畫面：先讓笨笨停下來、正在想的那句不要了，再回去選關。"""
        with self._cmd_lock:
            self._pending_cmd = None
            if self.future_info:
                self.future_info["discard"] = True
            self.future = self.future_info = None
        with self._stt_lock:
            self.stt_pending = None
        self.events.extend(self.session.stop())
        self._close_extra()                    # 開著的成就／說明一起收起來
        self._show_title(True)
        self.dirty = True

    def _show_extra(self, body):
        if not body:
            self._close_extra()
            return
        self.extra.value = ("<button class='bd-btn bd-extra-close' data-act='close-extra'>✕ 關閉</button>" + body)
        self.extra.layout.display = "block"

    def _close_extra(self):
        self.extra.value = ""
        self.extra.layout.display = "none"

    def _on_info(self, _=None):
        from ..render.hud import achievements_html
        if self.extra.layout.display == "block":
            self._close_extra()
        else:
            self._show_extra(achievements_html(self.progress) + WIDGET_HELP)

    def _reset(self, level):
        ok, msg = change_level(self.session, level)
        if ok:
            self._after_level_change()
        self._talk(msg)
        self.dirty = True

    def _set_dropdown(self, value):
        self._busy_ui = True
        try:
            self.dd_level.options = self._level_options()
            self.dd_level.value = value
        finally:
            self._busy_ui = False

    def _after_level_change(self):
        with self._cmd_lock:
            self._pending_cmd = None
            if self.future_info:
                self.future_info["discard"] = True
            self.future = self.future_info = None
        with self._stt_lock:
            self.stt_pending = None
        self.events.clear()
        self._close_extra()
        self._set_dropdown(self.session.game.level_id)

    def _next_unlocked(self):
        lid = self.session.game.level_id
        if lid in CAMPAIGN and CAMPAIGN.index(lid) + 1 < len(CAMPAIGN):
            return self.progress.is_unlocked(CAMPAIGN[CAMPAIGN.index(lid) + 1])
        return False

    # ---------- 背景遊戲迴圈 ----------
    def _wake_up(self, *_):
        self._wake.set()

    def _loop(self):
        was_over = False
        next_tick = time.perf_counter()
        while self.alive.is_set():
            self._wake.clear()
            try:
                g = self.session.game
                before = (g.steps, g.pos, g.facing, g.vacuum, g.driving)
                # 模型在想「新指令」時，笨笨先停下來聽（世界也一起暫停）。新計畫是照下指令那一刻的位置和方向算的；
                # 以前笨笨會照舊計畫多走 1–2 秒（2–3 步），新計畫到了就從錯的位置開始 → 走到乾淨的地方空吸、撞牆。
                # 舊計畫反正會被新計畫取代，停下來不會少做什麼；回饋回合是動作做完才問，不受影響。
                # v10：世界照固定節奏走（每 tick 一格）；中間被叫醒（回覆到了、串流的 say 到了）只處理回覆和重畫
                ev, now = [], time.perf_counter()
                if now >= next_tick:
                    next_tick += self.tick_s
                    if next_tick <= now:
                        next_tick = now + self.tick_s
                    if not self._listening():
                        ev = self.session.tick()
                g = self.session.game
                if ev:
                    self.events.extend(ev)
                    self.dirty = True
                if (g.steps, g.pos, g.facing, g.vacuum, g.driving) != before:   # v6：每走一步都要重畫，移動才連續
                    self.dirty = True
                fut = info = None
                with self._cmd_lock:
                    if self.future is not None and self.future.done():
                        fut, info = self.future, self.future_info
                        self.future = self.future_info = None
                if fut is not None:
                    try:
                        res = fut.result()
                    except Exception as exc:   # noqa: BLE001
                        res, self.say = None, f"（大腦當機：{type(exc).__name__}）"
                    if res is not None and not info.get("discard"):
                        self.events.extend(self.session.apply(info["command"], res, kind=info["kind"],
                                                              depth=info["depth"]))
                        if not (info.get("said") and info["said"] == res["say"] == self.say):
                            self._talk(res["say"] or "……")      # 串流先講過同一句就不再講（語音才不會唸兩次）
                    self.dirty = True
                if self.stt_future is not None and self.stt_future.done():
                    self._stt_finished()
                if self.future is None:
                    with self._cmd_lock:
                        pending, self._pending_cmd = self._pending_cmd, None
                    if pending is not None and not self.session.game.over:
                        self.session.pop_feedback()      # 玩家已經下了新指令，丟掉舊的自動回饋
                        self._take_input(pending[0], source=pending[1])
                if self.future is None:
                    fb = self.session.pop_feedback()
                    if fb:
                        info = {"command": fb["command"], "kind": "feedback", "depth": fb["depth"],
                                "t0": time.perf_counter()}
                        fb_fut = EXECUTOR.submit(self.session.think, fb["command"], fb,
                                                 on_say=functools.partial(self._early_say, info))
                        with self._cmd_lock:
                            if self.future is None:
                                self.future, self.future_info = fb_fut, info
                            else:
                                info["discard"] = True
                        fb_fut.add_done_callback(self._wake_up)
                        self.dirty = True
                over = self.session.game.over
                if over and not was_over:            # 剛結束：更新選關清單（可能解鎖了新關卡）
                    self._set_dropdown(self.session.game.level_id)
                    self.events.append(E("level_result", "🏁 這一關結束了：看正中間的結算卡片。"))
                    self.dirty = True
                was_over = over
                self._render()
                self._test_tick()
            except Exception as exc:   # noqa: BLE001
                self.side.value = f"<pre>背景迴圈錯誤：{html.escape(repr(exc))}</pre>"
            self._wake.wait(max(0.0, next_tick - time.perf_counter()))

    def _early_say(self, info, text):
        """（背景執行緒）串流先到的 say：先顯示、先唸，動作晚一點才到。被「停」取消的那句就不講。"""
        if info.get("discard"):
            return
        info["said"] = text
        self._talk(text)
        self.dirty = True
        self._wake_up()

    def _listening(self):
        """正在等模型回覆玩家剛下的指令（不是回饋回合）→ 笨笨停下來聽。"""
        info = self.future_info
        return self.future is not None and bool(info) and info.get("kind") == "command"

    def _render(self, force=False):
        thinking = self.future is not None
        if not (force or self.dirty or thinking):
            return
        self.dirty = False
        s = self.session
        info = self.future_info or {}
        # 串流先講話了：對話框顯示那句話（不再是「想一下…」），笨笨頭上的 🤔 留到動作到了才消失
        now = time.perf_counter()
        waiting = now - info.get("t0", now) if (thinking and not info.get("said")) else None
        with s.lock:
            values = {}
            if (key := static_key(s.game)) != self._static_key:       # v10：地圖這些沒變就不重送（先送，前端才對得上）
                self._static_key = key
                values["board_static"] = scene_static_html(s.game)
            board = scene_html(s.game, static=False, emotion=s.emotion, thinking=thinking, tick=self.tick_s,
                               meme=session_meme(s, thinking), acts=session_acts(s, self.cat_memes, thinking))
            result = result_card_html(s, has_next=self._next_unlocked()) if s.game.over else ""
            values.update({
                "board": board,
                "head": self._head_html(),
                "status": status_chips_html(s),
                "bubble": dialog_html(s, self.say, waiting is not None, waited=waiting or 0.0),
                "side": log_html(s, self.events),
                "result": result,
                "botw": self._bot_html(),
            })
        for name, value in values.items():
            w = getattr(self, name)
            if w.value != value:
                w.value = value
        show = "block" if result and not self.on_title else "none"
        if self.result.layout.display != show:
            self.result.layout.display = show

    def quit(self):
        if self.test_run is not None:
            self.test_run.stop()
        self.alive.clear()
        self._wake_up()
        self.closed = True
        self.cover.remove_class("bd-cover-live")      # 遊戲結束：封面停在靜態圖，不再佔著 GPU
        for w in self._controls:
            w.disabled = True
        self.say = "遊戲結束，謝謝遊玩！（重新執行這一格就能再玩）"
        self._render(force=True)


def play_widgets(level=None, mode="silly", tick=0.5, feedback_rounds=1, unlock_all=True, seed=None, view="3d",
                 voice="auto", tts=True, tts_backend="auto"):
    """▶️ 遊戲視窗（推薦）。在 Notebook 顯示一張啟動卡片：按「▶ 開啟遊戲視窗」開全畫面的獨立視窗（或「在這裡玩」）。

    level=None 會從「還沒破的第一關」開始（主畫面的 ⚙️ 設定可以換關、換模型）。
    tick：笨笨每移動一格（或轉 90 度）要幾秒；畫面上分成 30 幀播放（0.5 秒 ≈ 60 fps）。
    mode：玩家玩的時候固定是「賣蠢」（"silly"）；"serious" 只留給測試和評估用。
    view：保留相容用；v8 起遊戲畫面只有 3D（遊戲中 ⚙️ 選單的「🎥 換視角」：跟隨／笨笨視角／俯瞰／監視器）。
    tts：True＝笨笨的回答用語音唸出來（⚙️ 選單可以隨時關掉）。
    tts_backend："auto"＝優先用後端音檔 TTS（edge-tts／OpenAI TTS）透過 `<audio>` 播放以啟用 Chrome AEC 回音消除與語音插話；
    沒裝或設為 "off"／"browser" 時退回瀏覽器內建 speechSynthesis。
    voice："auto"＝有裝 Whisper 就用（按住 🎤 說話）；"off"＝不用 Whisper（🎤 改用瀏覽器語音辨識）；
    也可以直接給 `bendan.voice.connect_stt(...)` 回傳的後端。課程伺服器是 http，請用電腦內建聽寫。
    """
    global _ACTIVE_UI
    try:
        import ipywidgets  # noqa: F401
        from IPython.display import display
    except ImportError:
        print("沒有 ipywidgets：請改用 play() 文字模式，或把 Kernel 換成「Python 3 (ipykernel)」")
        return None
    progress = Progress(unlock_all=unlock_all)
    if level is None:
        level = progress.next_level()
    if not progress.is_unlocked(level):
        print(f"🔒 {level_title(level)} 還沒解鎖，先從第 1 關開始（或用 unlock_all=True）。")
        level = 1
    stt = None
    if voice not in (None, False, "off"):
        from .. import voice as voice_mod
        if isinstance(voice, str):
            # "auto" 安靜偵測：找不到 Whisper 就改用瀏覽器語音辨識，狀態寫在 🎤 的提示文字裡。
            # 不要在遊戲視窗上方印「找不到 Whisper」（課程伺服器一定沒有，錄影片會拍到）；明確指定後端時才印。
            stt = voice_mod.STATE.backend or voice_mod.connect_stt(voice, verbose=voice != "auto")
        else:
            stt = voice
    tts_be = None
    if tts and tts_backend not in (None, False, "off", "browser"):
        from .. import voice as voice_mod
        if isinstance(tts_backend, str):
            tts_be = voice_mod.TTS_STATE.backend or voice_mod.connect_tts(tts_backend, verbose=tts_backend != "auto")
        else:
            tts_be = tts_backend
        if tts_be is not None:
            voice_mod.prewarm(backend=tts_be)
    if _ACTIVE_UI is not None:
        _ACTIVE_UI.quit()
    _ACTIVE_UI = WidgetGame(level, mode, tick, feedback_rounds, progress=progress, seed=seed, view=view, stt=stt,
                            tts=tts, tts_backend=tts_be)
    display(_ACTIVE_UI.box)
    return _ACTIVE_UI
