  // ===== 🧊 3D 遊戲畫面（Three.js）— v8 起是唯一的畫面 =====
  // Python 每次重畫都放一份世界狀態 JSON 到 .bd-state；素材包（家具 OBJ、寵物 GLB）一開始就放在 .bd-assets。
  // v10：地圖、牆、家具另外放在 .bd-static（一關只送一次），兩份的 skey 對得上才合起來用。
  // 靜態場景（地板、牆、天花板、家具、燈）每一關只建一次；灰塵、物件、寵物、笨笨每次更新。
  // v8：牆壁加高、加天花板（俯瞰時自動「剖面」把牆降低、天花板隱形）；牆面就在格子邊界上，撞牆時笨笨真的貼上牆；
  //     受損兩階段（冒煙 → 爆炸）、掉進地洞、香蕉皮、地震……都有動畫和音效（音效跟 🔊 一起開關）。
  var T3 = null, loading3d = null, lastState = '', lastStatic = '', staticSt = null, firstSt = null;
  // 讀最新的世界狀態：靜態（有變才重新解析）＋動態。沒變、或靜態那份還沒到（skey 對不上）就回傳 null。
  function readState() {
    var s = q('.bd-state'), z = q('.bd-static');
    if (!s || !z || (s.textContent === lastState && z.textContent === lastStatic)) return null;
    if (z.textContent !== lastStatic) { lastStatic = z.textContent; staticSt = JSON.parse(lastStatic); }
    var dyn = JSON.parse(s.textContent);
    if (!staticSt || dyn.skey !== staticSt.skey) return null;
    lastState = s.textContent;
    return Object.assign({}, staticSt, dyn);
  }
  function check3d() {
    var host = q('.bd-3dhost'); if (!host) return;
    if (T3) { var st = readState(); if (st) T3.update(st); return; }
    var a = q('.bd-assets');
    if (!a || !a.textContent || loading3d) return;
    firstSt = readState() || firstSt;
    if (!firstSt) return;
    host.innerHTML = "<div class='bd-3dmsg'>🧊 正在佈置房間……（第一次要下載 three.js）</div>";
    var B = THREE_BASE;
    loading3d = Promise.all([import(B + '/+esm'), import(B + '/examples/jsm/loaders/GLTFLoader.js/+esm'),
      import(B + '/examples/jsm/loaders/OBJLoader.js/+esm'), import(B + '/examples/jsm/utils/SkeletonUtils.js/+esm'),
      import(B + '/examples/jsm/environments/RoomEnvironment.js/+esm')])
      .then(function (m) {
        return make3d({ THREE: m[0], GLTFLoader: m[1].GLTFLoader, OBJLoader: m[2].OBJLoader, clone: m[3].clone,
                        RoomEnvironment: m[4].RoomEnvironment }, host, JSON.parse(a.textContent));
      })
      .then(function (t) { T3 = t; T3.update(readState() || firstSt); if (root.__bendanMarkQuality) root.__bendanMarkQuality(); })
      .catch(function (err) {
        loading3d = null;
        host.innerHTML = "<div class='bd-3dmsg'>😵 3D 載入失敗：" + err.message +
          "<br>遊戲畫面需要網路下載 three.js（約 750 KB），請確認瀏覽器連得到 cdn.jsdelivr.net 後重新執行這一格。</div>";
      });
  }
  new MutationObserver(check3d).observe(root, { subtree: true, childList: true, characterData: true });
  check3d();

  // ---------- 🔈 音效（WebAudio 即時合成，不用下載音檔；跟 🔊 一起開關）----------
  var AC = null, noiseBuf = null, humNode = null;
  function soundOn() { return !!(bot.st && bot.st.tts); }
  function actx() {
    if (!AC) {
      var C = window.AudioContext || window.webkitAudioContext; if (!C) return null; AC = new C();
      var cp = AC.createDynamicsCompressor(); cp.threshold.value = -12; cp.knee.value = 8; cp.ratio.value = 5; cp.connect(AC.destination); AC.__bus = cp;
    }
    if (AC.state === 'suspended') AC.resume();
    return AC;
  }
  root.addEventListener('pointerdown', actx, true); root.addEventListener('keydown', actx, true);
  function out(a) { return a.__bus || a.destination; }
  function rumble(a, dur, vol, delay, cutoff) {      // 低頻轟隆聲（爆炸的餘震）
    var t = a.currentTime + (delay || 0), n = noise(a), f = a.createBiquadFilter(), g = a.createGain();
    n.loop = true; f.type = 'lowpass'; f.frequency.setValueAtTime(cutoff || 240, t); f.frequency.exponentialRampToValueAtTime(50, t + dur);
    env(a, g, t, vol, dur); n.connect(f).connect(g).connect(out(a)); n.start(t); n.stop(t + dur + 0.05);
  }
  function noise(a) {
    if (!noiseBuf) {
      noiseBuf = a.createBuffer(1, a.sampleRate * 1.5, a.sampleRate);
      var d = noiseBuf.getChannelData(0); for (var i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    }
    var s = a.createBufferSource(); s.buffer = noiseBuf; return s;
  }
  function env(a, g, t, peak, dur) {
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(peak, t + 0.01);
    g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
  }
  function tone(a, type, f0, f1, dur, vol, delay) {
    var t = a.currentTime + (delay || 0), o = a.createOscillator(), g = a.createGain();
    o.type = type; o.frequency.setValueAtTime(f0, t); o.frequency.exponentialRampToValueAtTime(Math.max(20, f1), t + dur);
    env(a, g, t, vol, dur); o.connect(g).connect(out(a)); o.start(t); o.stop(t + dur + 0.05);
  }
  function hiss(a, freq, q, dur, vol, delay, sweepTo) {
    var t = a.currentTime + (delay || 0), n = noise(a), f = a.createBiquadFilter(), g = a.createGain();
    f.type = 'bandpass'; f.frequency.setValueAtTime(freq, t); f.Q.value = q || 1;
    if (sweepTo) f.frequency.exponentialRampToValueAtTime(sweepTo, t + dur);
    env(a, g, t, vol, dur); n.connect(f).connect(g).connect(out(a)); n.start(t); n.stop(t + dur + 0.05);
  }
  function sfx(kind) {
    if (!soundOn()) return;
    var a = actx(); if (!a || a.state !== 'running') return;
    if (kind.indexOf('act_') === 0) { if (ACT_SFX[kind.slice(4)]) ACT_SFX[kind.slice(4)](a); return; }   // 迷因演出
    if (kind === 'bump') { tone(a, 'sine', 140, 45, 0.22, 0.5); hiss(a, 500, 0.7, 0.12, 0.35); }
    else if (kind === 'smoke') { hiss(a, 3500, 0.8, 0.9, 0.18); for (var i = 0; i < 5; i++) hiss(a, 2000 + i * 600, 4, 0.04, 0.25, 0.1 + i * 0.13); }
    else if (kind === 'boom') {                     // 爆炸：爆裂聲＋主爆炸＋胸口那一下＋低頻餘震＋零件掉滿地＋耳鳴
      hiss(a, 3200, 0.4, 0.2, 1.0); hiss(a, 1200, 0.5, 1.8, 0.95, 0, 70); rumble(a, 3.4, 1.0, 0, 280);
      tone(a, 'sine', 95, 26, 1.5, 1.0); tone(a, 'sine', 70, 24, 1.1, 0.75, 0.13); tone(a, 'square', 60, 30, 0.3, 0.22);
      for (var i = 0; i < 16; i++) { var f0 = 700 + Math.random() * 2800; tone(a, i % 2 ? 'triangle' : 'square', f0, f0 * 0.75, 0.04 + Math.random() * 0.08, 0.05 + Math.random() * 0.09, 0.4 + Math.random() * 2.0); }
      tone(a, 'sine', 3400, 3150, 2.8, 0.03, 0.3);
    }
    else if (kind === 'zap') { for (var z = 0; z < 7; z++) hiss(a, 4000 + Math.random() * 3500, 3, 0.04, 0.32, z * 0.06 + Math.random() * 0.03); tone(a, 'sawtooth', 140, 55, 0.3, 0.14); }
    else if (kind === 'crackle') { for (var c = 0; c < 3; c++) hiss(a, 5000 + Math.random() * 2500, 4, 0.025, 0.12, c * 0.05); }
    else if (kind === 'sputter') { for (var q = 0; q < 6; q++) tone(a, 'square', 95, 55, 0.07, 0.16, q * 0.13); hiss(a, 900, 0.8, 0.9, 0.25); }
    else if (kind === 'ignite') { hiss(a, 500, 0.7, 1.0, 0.55, 0, 2600); rumble(a, 1.2, 0.5, 0.05, 400); }
    else if (kind === 'fire') { for (var r = 0; r < 4; r++) hiss(a, 1800 + Math.random() * 2000, 2, 0.04, 0.07, r * 0.07 + Math.random() * 0.05); }
    else if (kind === 'alarm') { tone(a, 'square', 1850, 1850, 0.13, 0.12); tone(a, 'square', 1380, 1380, 0.13, 0.12, 0.17); }
    else if (kind === 'fall') { tone(a, 'sine', 900, 160, 0.75, 0.25); [0.8, 1.0, 1.15].forEach(function (d) { tone(a, 'sine', 120, 50, 0.15, 0.45, d); }); }
    else if (kind === 'rescue') { tone(a, 'triangle', 400, 800, 0.18, 0.2); }
    else if (kind === 'repair') { [523, 659, 784, 1047].forEach(function (f, i) { tone(a, 'triangle', f, f, 0.16, 0.22, i * 0.09); }); }
    else if (kind === 'gulp') { tone(a, 'sine', 300, 1100, 0.2, 0.3); hiss(a, 1500, 2, 0.25, 0.2); }
    else if (kind === 'spin') { tone(a, 'sawtooth', 300, 900, 0.35, 0.08); tone(a, 'sawtooth', 900, 250, 0.4, 0.08, 0.35); }
    else if (kind === 'quake') { hiss(a, 90, 0.7, 2.0, 0.8); tone(a, 'sine', 45, 35, 2.0, 0.5); }
    else if (kind === 'clean') { tone(a, 'sine', 880, 1320, 0.12, 0.12); }
    else if (kind === 'coin') { tone(a, 'square', 988, 988, 0.08, 0.08); tone(a, 'square', 1319, 1319, 0.3, 0.08, 0.08); }
    else if (kind === 'clear') { [523, 659, 784, 1047, 784, 1047].forEach(function (f, i) { tone(a, 'triangle', f, f, i === 5 ? 0.5 : 0.14, 0.2, i * 0.12); }); }
    else if (kind === 'meow') { tone(a, 'triangle', 650, 950, 0.18, 0.18); tone(a, 'triangle', 950, 560, 0.3, 0.16, 0.18); }
  }
  // ---------- 🐱 迷因演出的音效：全部用振盪器＋雜訊即時合成，沒有任何音檔；旋律都是自己寫的，不是翻原曲 ----------
  function voice(a, type, pitch, formants, dur, vol, delay, vib) {   // 有兩個共振峰的「人聲」：pitch／formants＝[[秒, 值], ...]
    var t = a.currentTime + (delay || 0), o = a.createOscillator(), g = a.createGain();
    o.type = type; o.frequency.setValueAtTime(pitch[0][1], t);
    pitch.slice(1).forEach(function (p) { o.frequency.linearRampToValueAtTime(p[1], t + p[0]); });
    g.gain.setValueAtTime(0.0001, t); g.gain.linearRampToValueAtTime(vol, t + 0.04);
    g.gain.setValueAtTime(vol, t + Math.max(0.05, dur - 0.1)); g.gain.linearRampToValueAtTime(0.0001, t + dur);
    g.connect(out(a));
    [0, 1].forEach(function (i) {
      var f = a.createBiquadFilter(), fg = a.createGain(); f.type = 'bandpass'; f.Q.value = i ? 9 : 6; fg.gain.value = i ? 0.7 : 1;
      f.frequency.setValueAtTime(formants[0][1][i], t);
      formants.slice(1).forEach(function (p) { f.frequency.linearRampToValueAtTime(p[1][i], t + p[0]); });
      o.connect(f).connect(fg).connect(g);
    });
    if (vib) { var l = a.createOscillator(), lg = a.createGain(); l.frequency.value = vib[0]; lg.gain.value = vib[1]; l.connect(lg).connect(o.frequency); l.start(t); l.stop(t + dur + 0.05); }
    o.start(t); o.stop(t + dur + 0.05);
  }
  function note(a, type, f, dur, vol, delay, o) {    // 樂器音：o.att 起音、o.lp 低通、o.vib [速度, 深度]、o.hold 持續音（最後才收）
    o = o || {};
    var t = a.currentTime + (delay || 0), osc = a.createOscillator(), g = a.createGain(), last = osc, att = o.att || 0.01;
    osc.type = type; osc.frequency.setValueAtTime(f, t);
    g.gain.setValueAtTime(0.0001, t); g.gain.linearRampToValueAtTime(vol, t + att);
    if (o.hold) { g.gain.setValueAtTime(vol, t + Math.max(att, dur - 0.3)); g.gain.linearRampToValueAtTime(0.0001, t + dur); }
    else g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    if (o.lp) { var lp = a.createBiquadFilter(); lp.type = 'lowpass'; lp.frequency.value = o.lp; osc.connect(lp); last = lp; }
    last.connect(g).connect(out(a));
    if (o.vib) { var l = a.createOscillator(), lg = a.createGain(); l.frequency.value = o.vib[0]; lg.gain.setValueAtTime(0, t); lg.gain.linearRampToValueAtTime(o.vib[1], t + Math.min(0.3, dur / 2)); l.connect(lg).connect(osc.frequency); l.start(t); l.stop(t + dur + 0.05); }
    osc.start(t); osc.stop(t + dur + 0.05);
  }
  var CLAP_AT = [0.55, 0.83, 1.11, 1.39, 1.67];               // 黑貓拍手的時間（秒）：動作和聲音共用
  var BEAT = 0.227;                                           // Maxwell／芭蕾的八分音符（約 132 BPM）
  var MAXWELL_NOTES = [523, 659, 784, 659, 587, 523, 587, 659, 523, 659, 784, 880, 784, 659, 587, 523];
  var ACT_SFX = {
    clap: function (a) { CLAP_AT.forEach(function (c) { hiss(a, 1400, 0.9, 0.07, 0.6, c); hiss(a, 2600, 1.5, 0.035, 0.35, c); }); },
    oiia: function (a) {                                      // 「oo-ii-aa」×2：鋸齒波＋共振峰滑音
      var P = [[0, 300]], F = [[0, [320, 800]]], OO = [320, 800], II = [280, 2250], AA = [750, 1150];
      [0, 0.95].forEach(function (b) {
        P.push([b + 0.25, 340], [b + 0.33, 430], [b + 0.58, 470], [b + 0.66, 380], [b + 0.92, 300]);
        F.push([b + 0.28, OO], [b + 0.33, II], [b + 0.6, II], [b + 0.66, AA], [b + 0.92, AA]);
      });
      P.sort(function (x, y) { return x[0] - y[0]; }); F.sort(function (x, y) { return x[0] - y[0]; });
      voice(a, 'sawtooth', P, F, 1.9, 0.9, 0.05);
    },
    huh: function (a) { hiss(a, 1800, 0.8, 0.09, 0.15); voice(a, 'sawtooth', [[0, 170], [0.12, 190], [0.4, 340]], [[0, [640, 1190]], [0.4, [600, 1300]]], 0.42, 0.9, 0.06); },
    sad_violin: function (a) {                                // 慢板下行（d 小調），鋸齒波＋顫音＋低通＝小提琴感
      var t = 0;
      [[440, 0.6], [392, 0.6], [349, 0.6], [330, 0.6], [294, 1.5]].forEach(function (n) {
        note(a, 'sawtooth', n[0], n[1] + 0.2, 0.1, t, { att: 0.15, lp: 2200, vib: [5.5, n[0] * 0.012], hold: true });
        note(a, 'sawtooth', n[0] / 2, n[1] + 0.2, 0.04, t, { att: 0.2, lp: 1200, hold: true });
        t += n[1];
      });
    },
    maxwell: function (a) {
      MAXWELL_NOTES.forEach(function (f, i) { note(a, 'square', f, BEAT * 0.9, 0.05, i * BEAT, { lp: 3000 }); });
      for (var i = 0; i < 8; i++) { note(a, 'triangle', i % 2 ? 196 : 131, BEAT * 1.8, 0.16, i * 2 * BEAT); tone(a, 'sine', 130, 42, 0.16, 0.3, i * 2 * BEAT); }
    },
    banana_cat: function (a) { [0, 1.5].forEach(function (d) { voice(a, 'sawtooth', [[0, 520], [0.3, 660], [1.2, 360]], [[0, [730, 1100]], [1.2, [700, 1000]]], 1.25, 0.8, d, [6, 18]); }); },
    scream_cat: function (a) { voice(a, 'sawtooth', [[0, 1000], [0.15, 1500], [0.8, 950]], [[0, [900, 2600]], [0.8, [800, 2400]]], 0.8, 0.5, 0, [22, 220]); hiss(a, 3000, 1.2, 0.7, 0.07); },
    backrooms: function (a) {                                 // 日光燈：60 Hz＋120 Hz 嗡嗡聲＋燈管閃的滋滋聲
      note(a, 'sine', 60, 4.0, 0.16, 0, { att: 0.3, hold: true }); note(a, 'sawtooth', 120, 4.0, 0.05, 0, { att: 0.3, lp: 420, hold: true });
      for (var i = 0; i < 14; i++) hiss(a, 2500 + Math.random() * 2500, 3, 0.02 + Math.random() * 0.03, 0.12, Math.random() * 3.8);
    },
    tung_sahur: function (a) {                                // 木頭敲擊越敲越快，最後一聲「Sahur」
      var t = 0.3, gap = 0.6;
      while (t < 5) { tone(a, 'sine', 190, 110, 0.12, 0.45, t); hiss(a, 900, 4, 0.05, 0.35, t); t += gap; gap = Math.max(0.14, gap * 0.86); }
      tone(a, 'sine', 90, 50, 0.5, 0.5, t);
      voice(a, 'sawtooth', [[0, 150], [0.5, 110]], [[0, [700, 1200]], [0.25, [700, 1200]], [0.3, [350, 800]], [0.55, [350, 800]]], 0.55, 0.7, t + 0.1);
    },
    tralalero: function (a) {
      [659, 784, 659, 784, 880, 784, 659, 523, 587, 659, 587, 523].forEach(function (f, i) { note(a, 'triangle', f, 0.18, 0.12, i * 0.2); });
      for (var i = 0; i < 6; i++) tone(a, 'sine', 130, 42, 0.16, 0.3, i * 0.4);
    },
    bombardiro: function (a) { note(a, 'sawtooth', 75, 2.2, 0.12, 0, { att: 0.4, lp: 300, hold: true, vib: [18, 6] }); tone(a, 'sine', 2000, 400, 1.2, 0.07, 0.6); },
    cappuccina: function (a) {                                // 「mi mi mi」音樂盒，跟 Maxwell 同調同速
      [0.45, 2.3].forEach(function (d) { [1319, 1319, 1568].forEach(function (f, i) { note(a, 'sine', f, 0.35, 0.08, d + i * BEAT); }); });
    }
  };
  function hum(on) {                                  // 吸塵模式的馬達聲
    var a = AC;
    if (!a || a.state !== 'running') return;
    on = on && soundOn();
    if (on && !humNode) {
      var n = noise(a), f = a.createBiquadFilter(), g = a.createGain();
      n.loop = true; f.type = 'bandpass'; f.frequency.value = 900; f.Q.value = 0.6; g.gain.value = 0.0001;
      n.connect(f).connect(g).connect(out(a)); n.start();
      g.gain.exponentialRampToValueAtTime(0.05, a.currentTime + 0.3);
      humNode = { n: n, g: g };
    } else if (!on && humNode) {
      var h = humNode; humNode = null;
      h.g.gain.exponentialRampToValueAtTime(0.0001, a.currentTime + 0.25); h.n.stop(a.currentTime + 0.3);
    }
  }

  // ---------- 場景設定 ----------
  // 家具：代號 → [疊起來的模型, 額外轉角]（Kenney 家具正面朝 +z；床要橫著靠牆）
  var FURN_MODELS = {
    sofa: [['loungeSofa']], tv: [['cabinetTelevision', 'televisionModern']], bookcase: [['bookcaseOpen']],
    armchair: [['loungeChair']], plant: [['pottedPlant']], lamp: [['lampRoundFloor']], speaker: [['speaker']],
    bed: [['bedSingle'], Math.PI / 2], wardrobe: [['bookcaseClosed']], nightstand: [['cabinetBedDrawerTable', 'plantSmall1']],
    fridge: [['kitchenFridge']], stove: [['kitchenStove']], sink: [['kitchenSink']],
    counter: [['kitchenCabinet', 'kitchenCoffeeMachine']], counter2: [['kitchenCabinetDrawer', 'kitchenMicrowave']],
    desk: [['desk', 'computerScreen']], shelf: [['bookcaseClosedWide']], bookcase2: [['bookcaseClosed']],
    toilet: [['toilet']], basin: [['bathroomSink']], washer: [['washer']], bathcab: [['bathroomCabinet', 'plantSmall2']],
    cabinet: [['kitchenCabinet']]
  };
  var FLOOR_STYLE = { '客廳': 'oak', '書房': 'walnut', '臥室': 'carpet', '廚房': 'tile', '浴室': 'smalltile' };
  var ROOM_PAINT = { '客廳': '#f2e8d7', '臥室': '#e4ddf1', '廚房': '#f4f4ef', '書房': '#dde8d6', '浴室': '#dcecf4' };
  var DIRS4 = [[0, -1], [1, 0], [0, 1], [-1, 0]];
  // 真實比例：1 格 = 50 公分，所以 1 公尺 = 2 個場景單位（U）。笨笨直徑約 36 公分（0.73 單位）、牆高 2.4 公尺、門高 2 公尺
  var U = 2, WALL_H = 2.4 * U, DOOR_H = 2.0 * U, CUT_H = 0.3 * U, R_BOT = 0.385, KS = 0.094;
  // 家具的真實高度（公尺）：佔的格子只有 50 公分深，模型先等比例塞進格子，再往上拉到真實高度
  var REAL_H = { sofa: 0.85, tv: 0.5, bookcase: 1.8, armchair: 0.85, plant: 1.1, lamp: 1.6, speaker: 1.0, bed: 0.55, wardrobe: 2.0,
                 nightstand: 0.55, fridge: 1.8, stove: 0.9, sink: 0.9, counter: 0.9, counter2: 0.9, desk: 0.75, shelf: 1.9,
                 bookcase2: 1.8, toilet: 0.75, basin: 0.85, washer: 0.85, bathcab: 0.8, cabinet: 0.9 };
  // 畫質（研究報告的 3D 效能建議）：像素比上限、陰影貼圖 ≤ 1024（中）、動態燈光數、粒子上限、家具要不要投影
  var QUALITY = {
    low: { label: '低', pr: 1, shadow: 0, lights: 0, parts: 160, furnShadow: false },
    mid: { label: '中', pr: 1.5, shadow: 1024, lights: 3, parts: 280, furnShadow: false },
    high: { label: '高', pr: 2, shadow: 2048, lights: 6, parts: 420, furnShadow: true }
  };
  var QORDER = ['low', 'mid', 'high'], QCYCLE = ['auto', 'low', 'mid', 'high'];
  // v10：預設「自動」（從中開始，卡了就降一級、一直很順就升一級）；手動選低／中／高就固定不動
  var FS_MAX_BUFFER_W = 1920;                                   // 繪圖緩衝區最寬 1920 px（4K 螢幕也不會畫 3840 寬）
  function savedQuality() { try { var q = localStorage.getItem('bendan-quality'); return QUALITY[q] ? q : 'auto'; } catch (e) { return 'auto'; } }
  var FAIL_TXT = { exploded: '💥 笨笨爆炸了', out_of_battery: '🪫 沒電了', time_up: '👣 步數用完了' };

  // 3D 小工具（遊戲場景和主畫面封面 title3d.js 共用）：程式產生的貼圖、材質、零件合併、地上的接觸陰影
  function bot3dKit(THREE) {
    function canvasTex(draw, size, repeat, h) {
      var c = document.createElement('canvas'); c.width = size || 512; c.height = h || c.width; draw(c.getContext('2d'), c.width, c.height);
      var t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.wrapS = t.wrapT = THREE.RepeatWrapping;
      t.anisotropy = 8; if (repeat) t.repeat.set(repeat, repeat); return t;
    }
    // 材質（M）、會投影也接受陰影的 mesh
    var M = function (c, r, extra) { return new THREE.MeshPhysicalMaterial(Object.assign({ color: c, roughness: r === undefined ? 0.5 : r }, extra || {})); };
    function mesh(geo, mat, y) { var m = new THREE.Mesh(geo, mat); m.castShadow = true; m.receiveShadow = true; if (y !== undefined) m.position.y = y; return m; }
    // 合併幾何：把好幾個小零件烤成一個 BufferGeometry（少很多 draw call）
    function mergeParts(list) {          // list: [[geometry, Object3D 的位置／旋轉／縮放], ...]
      var pos = [], nor = [], n = 0;
      list.forEach(function (it) {
        it[1].updateMatrix(); var g = (it[0].index ? it[0].toNonIndexed() : it[0].clone()); g.applyMatrix4(it[1].matrix);
        pos.push(g.attributes.position.array); nor.push(g.attributes.normal.array); n += g.attributes.position.array.length; g.dispose();
      });
      var P = new Float32Array(n), N = new Float32Array(n), o = 0;
      pos.forEach(function (a, i) { P.set(a, o); N.set(nor[i], o); o += a.length; });
      var out = new THREE.BufferGeometry(); out.setAttribute('position', new THREE.BufferAttribute(P, 3)); out.setAttribute('normal', new THREE.BufferAttribute(N, 3));
      out.computeBoundingSphere(); return out;
    }
    var contactTex = canvasTex(function (g, S) {
      var gr = g.createRadialGradient(S / 2, S / 2, S * 0.1, S / 2, S / 2, S * 0.5); gr.addColorStop(0, 'rgba(0,0,0,0.35)'); gr.addColorStop(1, 'rgba(0,0,0,0)');
      g.fillStyle = gr; g.fillRect(0, 0, S, S);
    }, 64);
    var contactMat = new THREE.MeshBasicMaterial({ map: contactTex, transparent: true, depthWrite: false });
    return { canvasTex: canvasTex, M: M, mesh: mesh, mergeParts: mergeParts, contactTex: contactTex, contactMat: contactMat };
  }

  // ---------- 笨笨（掃地機器人）：本地座標 −z＝前方。body 裡的零件爆炸時會飛出去 ----------
  // 遊戲場景（make3d）和主畫面封面（title3d.js）用同一個模型；shadows＝畫面有沒有開陰影（沒開就顯示假陰影）
  function makeBot(THREE, K, shadows) {
    var M = K.M, mesh = K.mesh, mergeParts = K.mergeParts, canvasTex = K.canvasTex, contactMat = K.contactMat, contactTex = K.contactTex;
    var robot = new THREE.Group(), body = new THREE.Group(); robot.add(body);
    // 外殼側面：用曲線取樣，上下緣都是圓角（倒角），反光比較柔
    var V2 = function (x, y) { return new THREE.Vector2(x, y); };
    var shellProfile = [V2(0, 0.02)].concat(new THREE.SplineCurve([V2(0.3, 0.02), V2(0.34, 0.026), V2(0.358, 0.044), V2(0.365, 0.072), V2(0.363, 0.104),
                        V2(0.351, 0.132), V2(0.327, 0.148), V2(0.298, 0.153)]).getPoints(18), [V2(0, 0.153)]);
    var shellMat = M('#24282f', 0.35, { clearcoat: 1, clearcoatRoughness: 0.2 });
    var shell = mesh(new THREE.LatheGeometry(shellProfile, 80), shellMat); body.add(shell);
    var lidMat = M('#98c1d9', 0.25, { clearcoat: 1, clearcoatRoughness: 0.1 });
    var lid = mesh(new THREE.CylinderGeometry(0.3, 0.3, 0.012, 64), lidMat, 0.156); body.add(lid);
    var ringMat = new THREE.MeshStandardMaterial({ color: '#38bdf8', emissive: '#38bdf8', emissiveIntensity: 1.6 });
    var ring = new THREE.Mesh(new THREE.TorusGeometry(0.305, 0.006, 8, 96), ringMat); ring.rotation.x = Math.PI / 2; ring.position.y = 0.158; body.add(ring);
    var lidar = new THREE.Group(); lidar.position.set(0, 0.185, 0.14);
    lidar.add(mesh(new THREE.CylinderGeometry(0.065, 0.07, 0.05, 32), M('#1f2329', 0.3, { clearcoat: 1 })));
    var lens = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.014, 0.02), new THREE.MeshBasicMaterial({ color: '#ff3b3b', toneMapped: false })); lens.position.set(0, 0.005, -0.066); lidar.add(lens);
    var band = new THREE.Mesh(new THREE.CylinderGeometry(0.071, 0.071, 0.012, 32), M('#0f172a', 0.1, { metalness: 0.5 })); band.position.y = 0.005; lidar.add(band);
    body.add(lidar);
    var bumper = mesh(new THREE.TorusGeometry(0.362, 0.022, 10, 48, Math.PI * 0.9), M('#3a3f47', 0.6), 0.075);
    bumper.rotation.x = Math.PI / 2; bumper.rotation.z = Math.PI * 1.05; body.add(bumper);
    var arrowShape = new THREE.Shape(); arrowShape.moveTo(0, -0.2); arrowShape.lineTo(0.09, -0.06); arrowShape.lineTo(0.035, -0.06);
    arrowShape.lineTo(0.035, 0.0); arrowShape.lineTo(-0.035, 0.0); arrowShape.lineTo(-0.035, -0.06); arrowShape.lineTo(-0.09, -0.06); arrowShape.lineTo(0, -0.2);
    var arrow = new THREE.Mesh(new THREE.ShapeGeometry(arrowShape), new THREE.MeshStandardMaterial({ color: '#ffb703', emissive: '#a86b00', emissiveIntensity: 0.6 }));
    arrow.rotation.x = -Math.PI / 2; arrow.position.set(0, 0.164, -0.07); arrow.scale.setScalar(0.62); body.add(arrow);
    // LED 臉（表情跟著心情、受損狀態變）
    var faceCanvas = document.createElement('canvas'); faceCanvas.width = 128; faceCanvas.height = 64;
    var faceTex = new THREE.CanvasTexture(faceCanvas); faceTex.colorSpace = THREE.SRGBColorSpace;
    var face = new THREE.Mesh(new THREE.PlaneGeometry(0.26, 0.13), new THREE.MeshBasicMaterial({ map: faceTex, toneMapped: false }));
    face.rotation.x = -Math.PI / 2; face.position.set(0, 0.1635, -0.005); body.add(face);
    var faceKey = '';
    var fireLight = new THREE.PointLight(0xff7a2a, 0, 2.5, 2); fireLight.position.y = 0.35; robot.add(fireLight);   // 第 4 級起火的火光
    var robotBlob = new THREE.Mesh(new THREE.PlaneGeometry(0.95, 0.95), contactMat);   // 畫質「低」關掉陰影時的假陰影
    robotBlob.rotation.x = -Math.PI / 2; robotBlob.position.y = 0.004; robotBlob.visible = !shadows; robot.add(robotBlob);
    function drawFace(key) {
      if (key === faceKey) return; faceKey = key;
      var g = faceCanvas.getContext('2d'), W = 128, H = 64, col = key === 'hurt' || key === 'dead' ? '#ff6b6b' : '#5ef2ff';
      g.fillStyle = '#0b1220'; g.fillRect(0, 0, W, H);
      g.fillStyle = col; g.strokeStyle = col; g.lineWidth = 7; g.lineCap = 'round';
      function eye(x, kind) {
        g.beginPath();
        if (kind === 'happy') { g.arc(x, 40, 14, Math.PI * 1.1, Math.PI * 1.9); g.stroke(); }
        else if (kind === 'x') { g.moveTo(x - 11, 20); g.lineTo(x + 11, 42); g.moveTo(x + 11, 20); g.lineTo(x - 11, 42); g.stroke(); }
        else if (kind === 'angry') { g.moveTo(x - 13, 22 + (x < 64 ? -4 : 4)); g.lineTo(x + 13, 22 + (x < 64 ? 4 : -4)); g.stroke(); g.fillRect(x - 9, 30, 18, 14); }
        else if (kind === 'sad') { g.fillRect(x - 9, 30, 18, 14); g.moveTo(x - 13, 24 + (x < 64 ? 4 : -4)); g.lineTo(x + 13, 24 + (x < 64 ? -4 : 4)); g.stroke(); }
        else if (kind === 'wide') { g.arc(x, 32, 13, 0, 7); g.fill(); g.fillStyle = '#0b1220'; g.beginPath(); g.arc(x, 32, 5, 0, 7); g.fill(); g.fillStyle = col; }
        else if (kind === 'cool') { g.fillRect(x - 15, 24, 30, 12); }
        else if (kind === 'dot') { g.arc(x, 34, 5, 0, 7); g.fill(); }
        else if (kind === 'swirl') { for (var a = 0; a < 12; a += 0.4) g.lineTo(x + Math.cos(a) * a * 1.1, 32 + Math.sin(a) * a * 1.1); g.lineWidth = 3; g.stroke(); g.lineWidth = 7; }
        else { g.roundRect ? g.roundRect(x - 10, 18, 20, 28, 8) : g.rect(x - 10, 18, 20, 28); g.fill(); }
      }
      var k = { happy: 'happy', angry: 'angry', sad: 'sad', scared: 'wide', cool: 'cool', think: 'dot', hurt: 'swirl', dead: 'x' }[key] || 'n';
      eye(40, k); eye(88, k);
      if (key === 'think') { g.beginPath(); g.arc(64, 34, 5, 0, 7); g.fill(); }
      if (key === 'love') { g.font = '30px sans-serif'; g.textAlign = 'center'; g.fillText('♥', 40, 44); g.fillText('♥', 88, 44); }
      faceTex.needsUpdate = true;
    }
    drawFace('n');
    // 邊刷：中心轂＋三束扇形刷毛（合併成一個 mesh，轉起來跟以前一樣）
    var brushGeo = (function () {
      var list = [], hub = new THREE.Object3D(); list.push([new THREE.CylinderGeometry(0.02, 0.022, 0.012, 12), hub]);
      for (var i = 0; i < 3; i++) for (var j = 0; j < 7; j++) {
        var a = i * Math.PI * 2 / 3 + (j - 3) * 0.05, o = new THREE.Object3D(), len = 0.09 + (j % 2) * 0.012;
        o.position.set(Math.cos(a) * (0.014 + len / 2), -0.002 - (j % 3) * 0.0008, -Math.sin(a) * (0.014 + len / 2)); o.rotation.set(0, a, -0.06);
        list.push([new THREE.BoxGeometry(len, 0.0022, 0.0022), o]);
      }
      return mergeParts(list);
    })();
    var brushes = [], bristleMat = M('#9ca3af', 0.8);
    [-0.2, 0.2].forEach(function (x) {
      var b = new THREE.Group(); b.position.set(x, 0.012, -0.24);
      b.add(new THREE.Mesh(brushGeo, bristleMat));
      body.add(b); brushes.push(b);
    });
    // 細部零件（畫質「低」藏起來）：保險桿的縫和橡膠條、上蓋分割線、集塵盒的縫、前輪 → 一個深色 mesh；按鈕、充電接點 → 一個金屬 mesh
    var robotFine = [], part = function (geo, px, py, pz, rx, ry, rz) { var o = new THREE.Object3D(); o.position.set(px, py, pz); o.rotation.set(rx || 0, ry || 0, rz || 0); return [geo, o]; };
    var seamList = [
      part(new THREE.TorusGeometry(0.364, 0.004, 4, 48, Math.PI * 0.9), 0, 0.098, 0, Math.PI / 2, 0, Math.PI * 1.05),    // 保險桿上下的縫
      part(new THREE.TorusGeometry(0.362, 0.004, 4, 48, Math.PI * 0.9), 0, 0.052, 0, Math.PI / 2, 0, Math.PI * 1.05),
      part(new THREE.TorusGeometry(0.382, 0.009, 6, 48, Math.PI * 0.86), 0, 0.075, 0, Math.PI / 2, 0, Math.PI * 1.07),   // 橡膠防撞條
      part(new THREE.TorusGeometry(0.27, 0.0025, 4, 72), 0, 0.1625, 0, Math.PI / 2),                                    // 上蓋的分割線
      part(new THREE.BoxGeometry(0.51, 0.003, 0.005), 0, 0.1625, 0.085),
      part(new THREE.TorusGeometry(0.364, 0.003, 4, 24, Math.PI * 0.4), 0, 0.112, 0, Math.PI / 2, 0, Math.PI * 0.3),     // 後面的集塵盒
      part(new THREE.BoxGeometry(0.1, 0.01, 0.02), 0, 0.142, 0.33),
      part(new THREE.CylinderGeometry(0.022, 0.022, 0.016, 12), 0, 0.022, -0.25, 0, 0, Math.PI / 2),                     // 前面的萬向輪
      part(new THREE.CylinderGeometry(0.036, 0.036, 0.008, 12), 0, 0.044, -0.25)
    ];
    [0.3, 0.7].forEach(function (k) { var a = Math.PI * k; seamList.push(part(new THREE.BoxGeometry(0.004, 0.075, 0.004), Math.cos(a) * 0.364, 0.074, Math.sin(a) * 0.364)); });
    var seams = mesh(mergeParts(seamList), M('#0d0f12', 0.7)); seams.castShadow = false; body.add(seams); robotFine.push(seams);
    var metalBits = mesh(mergeParts([
      part(new THREE.CylinderGeometry(0.02, 0.021, 0.008, 20), -0.05, 0.164, -0.2), part(new THREE.CylinderGeometry(0.02, 0.021, 0.008, 20), 0.05, 0.164, -0.2),   // 電源鍵、回充鍵
      part(new THREE.BoxGeometry(0.05, 0.004, 0.026), -0.07, 0.019, -0.28), part(new THREE.BoxGeometry(0.05, 0.004, 0.026), 0.07, 0.019, -0.28)                 // 底下的充電接點
    ]), M('#c9ced6', 0.25, { metalness: 0.9 })); metalBits.castShadow = false; body.add(metalBits); robotFine.push(metalBits);
    // 狀態燈：會「呼吸」（loop 裡慢慢變亮變暗）
    var LED_GREEN = new THREE.Color('#22c55e'), LED_AMBER = new THREE.Color('#f59e0b'), LED_RED = new THREE.Color('#ef4444');
    var ledMat = new THREE.MeshStandardMaterial({ color: '#22c55e', emissive: '#22c55e', emissiveIntensity: 1 });
    var statusLed = new THREE.Mesh(new THREE.CylinderGeometry(0.009, 0.009, 0.006, 12), ledMat); statusLed.position.set(0, 0.164, -0.25); body.add(statusLed); robotFine.push(statusLed);
    // 底部的發光燈條（只是自發光材質，不是真的燈）＋地上淡淡的光暈貼圖
    var glowMat = new THREE.MeshBasicMaterial({ color: '#38bdf8', toneMapped: false, transparent: true, opacity: 0.9 });
    var underRing = new THREE.Mesh(new THREE.TorusGeometry(0.33, 0.006, 6, 72), glowMat); underRing.rotation.x = Math.PI / 2; underRing.position.y = 0.014; body.add(underRing); robotFine.push(underRing);
    var glowTex = canvasTex(function (g, S) {
      var gr = g.createRadialGradient(S / 2, S / 2, 0, S / 2, S / 2, S / 2);
      gr.addColorStop(0, 'rgba(56,189,248,0)'); gr.addColorStop(0.5, 'rgba(56,189,248,0)'); gr.addColorStop(0.64, 'rgba(56,189,248,0.9)'); gr.addColorStop(1, 'rgba(56,189,248,0)');
      g.fillStyle = gr; g.fillRect(0, 0, S, S);
    }, 128);
    var floorGlowMat = new THREE.MeshBasicMaterial({ map: glowTex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: 0.3, toneMapped: false });
    var floorGlow = new THREE.Mesh(new THREE.PlaneGeometry(1.1, 1.1), floorGlowMat); floorGlow.rotation.x = -Math.PI / 2; floorGlow.position.y = 0.005; floorGlow.renderOrder = 3;
    robot.add(floorGlow); robotFine.push(floorGlow);
    [-1, 1].forEach(function (s) { var w = mesh(new THREE.CylinderGeometry(0.06, 0.06, 0.04, 20), M('#111', 0.8), 0.06); w.rotation.z = Math.PI / 2; w.position.x = s * 0.28; body.add(w); });
    var headlight = new THREE.SpotLight(0xfff3d6, 0, 6, 0.6, 0.5, 1.2); headlight.position.set(0, 0.2, -0.2);
    headlight.target.position.set(0, 0, -2); robot.add(headlight, headlight.target);
    var robotBlob = new THREE.Mesh(new THREE.PlaneGeometry(1.0, 1.0), new THREE.MeshBasicMaterial({ map: contactTex, transparent: true, depthWrite: false, opacity: 0.9 }));
    robotBlob.rotation.x = -Math.PI / 2; robotBlob.position.y = 0.0035; robot.add(robotBlob);
    return { robot: robot, body: body, shell: shell, shellMat: shellMat, lidMat: lidMat, ringMat: ringMat, lidar: lidar, face: face,
             fireLight: fireLight, robotBlob: robotBlob, drawFace: drawFace, brushes: brushes, robotFine: robotFine, LED_GREEN: LED_GREEN,
             LED_AMBER: LED_AMBER, LED_RED: LED_RED, ledMat: ledMat, glowMat: glowMat, floorGlow: floorGlow, floorGlowMat: floorGlowMat, headlight: headlight };
  }

  async function make3d(L, host, assets) {
    var THREE = L.THREE, KIT = bot3dKit(THREE), canvasTex = KIT.canvasTex, M = KIT.M, mesh = KIT.mesh, mergeParts = KIT.mergeParts;
    var contactTex = KIT.contactTex, contactMat = KIT.contactMat;
    host.innerHTML = '';
    var qmode = savedQuality(), quality = qmode === 'auto' ? 'mid' : qmode, Q = QUALITY[quality];   // 自動：從「中」開始
    var renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
    renderer.shadowMap.enabled = Q.shadow > 0; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.05;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    host.appendChild(renderer.domElement);
    var CAMS = [['follow', '🎥 跟隨'], ['eye', '👀 笨笨視角'], ['top', '🗺️ 俯瞰'], ['cctv', '📹 監視器']];
    var bar = document.createElement('div'); bar.className = 'bd-3dbar';
    bar.innerHTML = "<button class='bd-btn on' data-camnext='1' title='按一下換下一個視角（跟隨 → 笨笨視角 → 俯瞰 → 監視器）'>🎥 跟隨 ▸</button>";
    host.appendChild(bar);
    var over = document.createElement('div'); over.className = 'bd-3dover'; host.appendChild(over);
    var rec = document.createElement('div'); rec.className = 'bd-rec'; host.appendChild(rec);
    var hint = document.createElement('div'); hint.className = 'bd-3dhint'; host.appendChild(hint);
    var recBadge = document.createElement('div'); recBadge.className = 'bd-recbadge'; host.appendChild(recBadge);
    var recDone = document.createElement('div'); recDone.className = 'bd-recdone'; host.appendChild(recDone);

    var scene = new THREE.Scene();
    scene.background = new THREE.Color('#cfd9e2');
    scene.fog = new THREE.Fog('#cfd9e2', 18, 48);
    var pmrem = new THREE.PMREMGenerator(renderer);
    var envTex = pmrem.fromScene(new L.RoomEnvironment(), 0.04).texture; scene.environment = envTex;
    var camera = new THREE.PerspectiveCamera(62, 1.6, 0.03, 140);
    var hemi = new THREE.HemisphereLight(0xfff6ea, 0x8c7a66, 0.55); scene.add(hemi);
    var sun = new THREE.DirectionalLight(0xfff0d8, 1.3);
    sun.castShadow = true; sun.shadow.mapSize.set(Q.shadow || 512, Q.shadow || 512); sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.03;
    scene.add(sun, sun.target);
    var ground = new THREE.Mesh(new THREE.PlaneGeometry(240, 240), new THREE.MeshStandardMaterial({ color: '#b9c7a3', roughness: 1 }));
    ground.rotation.x = -Math.PI / 2; ground.position.y = -0.03; ground.receiveShadow = true; scene.add(ground);

    // ---------- 程式產生的材質 ----------
    function rnd(seed) { var s = Math.floor(seed) % 2147483647; if (s <= 0) s += 2147483646; return function () { s = s * 16807 % 2147483647; return (s - 1) / 2147483646; }; }
    function shade(hex, k) {
      var c = new THREE.Color(hex); c.r = Math.min(1, c.r * k); c.g = Math.min(1, c.g * k); c.b = Math.min(1, c.b * k); return '#' + c.getHexString();
    }
    function planks(base, dark, seed) {
      return canvasTex(function (g, S) {
        var r = rnd(seed), rows = 6, h = S / rows;
        g.fillStyle = base; g.fillRect(0, 0, S, S);
        for (var i = 0; i < rows; i++) {
          var off = r() * S * 0.75;
          for (var k = -2; k < 2; k++) {
            var x0 = off + k * S * 0.75, tone = 0.88 + r() * 0.2;
            g.fillStyle = shade(base, tone); g.fillRect(x0, i * h, S * 0.75, h);
            g.strokeStyle = 'rgba(0,0,0,0.06)';
            for (var j = 0; j < 9; j++) { g.beginPath(); var yy = i * h + r() * h; g.moveTo(x0, yy); g.bezierCurveTo(x0 + S * 0.25, yy + (r() - 0.5) * 8, x0 + S * 0.5, yy + (r() - 0.5) * 8, x0 + S * 0.75, yy); g.stroke(); }
            g.fillStyle = dark; g.fillRect(x0, i * h, 2, h);
          }
          g.fillStyle = dark; g.fillRect(0, i * h, S, 2);
        }
      }, 512);
    }
    function tiles(a, b, n, grout, subway) {
      return canvasTex(function (g, S) {
        var c = S / n, r = rnd(n * 97);
        g.fillStyle = grout; g.fillRect(0, 0, S, S);
        var hh = subway ? c / 2 : c, nr = subway ? n * 2 : n;
        for (var j = 0; j < nr; j++) for (var i = -1; i < n; i++) {
          var off = subway && j % 2 ? c / 2 : 0;
          g.fillStyle = shade((i + j) % 2 ? a : b, 0.95 + r() * 0.08);
          g.fillRect(i * c + off + 2, j * hh + 2, c - 4, hh - 4);
        }
      }, 512);
    }
    function carpet(base) {
      return canvasTex(function (g, S) {
        var r = rnd(7); g.fillStyle = base; g.fillRect(0, 0, S, S);
        for (var i = 0; i < 9000; i++) { g.fillStyle = 'rgba(' + (r() < 0.5 ? '0,0,0' : '255,255,255') + ',' + (0.04 + r() * 0.05) + ')'; g.fillRect(r() * S, r() * S, 2, 2); }
      }, 256);
    }
    function plaster(seed) {
      return canvasTex(function (g, S) {
        var r = rnd(seed || 3); g.fillStyle = '#ffffff'; g.fillRect(0, 0, S, S);
        for (var i = 0; i < 5000; i++) { g.fillStyle = 'rgba(120,100,80,' + r() * 0.045 + ')'; g.fillRect(r() * S, r() * S, 3, 3); }
      }, 256);
    }
    function gradTex(stops, w, h, vertical) {
      return canvasTex(function (g, W, H) {
        var gr = vertical ? g.createLinearGradient(0, 0, 0, H) : g.createLinearGradient(0, 0, W, 0);
        stops.forEach(function (s) { gr.addColorStop(s[0], s[1]); }); g.fillStyle = gr; g.fillRect(0, 0, W, H);
      }, w || 64, null, h || 64);
    }
    var plasterTex = plaster(3);
    var FLOOR_MATS = {
      oak: new THREE.MeshStandardMaterial({ map: planks('#c89b6a', '#8a6440', 11), roughness: 0.5 }),
      walnut: new THREE.MeshStandardMaterial({ map: planks('#8b5e3c', '#5a3a22', 23), roughness: 0.45 }),
      carpet: new THREE.MeshStandardMaterial({ map: carpet('#b9aecb'), roughness: 1 }),
      tile: new THREE.MeshStandardMaterial({ map: tiles('#f2f2ee', '#dcdcd6', 4, '#b9b5ad'), roughness: 0.22 }),
      smalltile: new THREE.MeshStandardMaterial({ map: tiles('#cfe3ee', '#b8d2e0', 8, '#8fa9b8'), roughness: 0.18 })
    };
    var WALL_TEX = {
      '廚房': tiles('#fbfbf8', '#f1f0ea', 6, '#cfcabe', true),
      '浴室': tiles('#e3f0f6', '#d3e6ef', 8, '#a9c2cf')
    };
    var paintMats = {};
    function paint(room) {
      if (!paintMats[room]) {
        var tex = WALL_TEX[room];
        paintMats[room] = new THREE.MeshStandardMaterial(tex ? { map: tex, roughness: 0.3 } : { map: plasterTex, color: ROOM_PAINT[room] || ROOM_PAINT['客廳'], roughness: 0.92 });
      }
      return paintMats[room];
    }
    var extMat = new THREE.MeshStandardMaterial({ map: plasterTex, color: '#e6dccb', roughness: 0.95 });
    var cutMat = new THREE.MeshStandardMaterial({ color: '#4b4038', roughness: 0.9 });
    var trimMat = new THREE.MeshStandardMaterial({ color: '#fbf7ef', roughness: 0.5 });
    var woodTrim = new THREE.MeshStandardMaterial({ color: '#7b5a3c', roughness: 0.55 });
    var wainMat = new THREE.MeshStandardMaterial({ map: planks('#6f4a2f', '#4a2f1c', 31), roughness: 0.5 });
    var ceilMat = new THREE.MeshStandardMaterial({ map: plasterTex, color: '#fbfaf6', roughness: 1, emissive: '#efe9de', emissiveIntensity: 0.32 });
    var fogMat = new THREE.MeshBasicMaterial({ color: '#0d0f18' });
    var aoTex = gradTex([[0, 'rgba(0,0,0,0.42)'], [0.35, 'rgba(0,0,0,0.12)'], [1, 'rgba(0,0,0,0)']], 8, 64, true);
    aoTex.wrapS = aoTex.wrapT = THREE.ClampToEdgeWrapping;
    var aoMat = new THREE.MeshBasicMaterial({ map: aoTex, transparent: true, depthWrite: false });
    var skyTex = canvasTex(function (g, W, H) {
      var gr = g.createLinearGradient(0, 0, 0, H); gr.addColorStop(0, '#7fb6e8'); gr.addColorStop(0.7, '#cfe6f7'); gr.addColorStop(1, '#e9f3e0');
      g.fillStyle = gr; g.fillRect(0, 0, W, H);
      g.fillStyle = 'rgba(255,255,255,0.85)';
      [[30, 30, 18], [52, 26, 14], [70, 34, 12], [100, 18, 10]].forEach(function (c) { g.beginPath(); g.arc(c[0], c[1], c[2], 0, 7); g.fill(); });
      g.fillStyle = '#8fb48a'; g.beginPath(); g.moveTo(0, H); g.quadraticCurveTo(W * 0.3, H * 0.62, W * 0.6, H * 0.85); g.quadraticCurveTo(W * 0.8, H * 0.7, W, H * 0.8); g.lineTo(W, H); g.fill();
    }, 128, null, 160);
    var glassMat = new THREE.MeshBasicMaterial({ map: skyTex, toneMapped: false });
    var curtainTex = canvasTex(function (g, W, H) { for (var i = 0; i < W; i += 8) { g.fillStyle = i % 16 ? '#d8c3a5' : '#c9b190'; g.fillRect(i, 0, 8, H); } }, 64);
    var curtainMat = new THREE.MeshStandardMaterial({ map: curtainTex, roughness: 1, side: THREE.DoubleSide });
    var ARTS = [0, 1, 2, 3].map(function (k) {
      return new THREE.MeshStandardMaterial({ roughness: 0.6, map: canvasTex(function (g, W, H) {
        var r = rnd(100 + k * 17), pal = [['#264653', '#2a9d8f', '#e9c46a', '#f4a261', '#e76f51'], ['#3d5a80', '#98c1d9', '#e0fbfc', '#ee6c4d'],
          ['#606c38', '#283618', '#fefae0', '#dda15e'], ['#ffcdb2', '#ffb4a2', '#e5989b', '#b5838d']][k];
        g.fillStyle = pal[2]; g.fillRect(0, 0, W, H);
        if (k === 2) {                                   // 風景畫
          g.fillStyle = '#a8dadc'; g.fillRect(0, 0, W, H * 0.55);
          g.fillStyle = pal[0]; g.beginPath(); g.moveTo(0, H * 0.6); g.lineTo(W * 0.35, H * 0.25); g.lineTo(W * 0.7, H * 0.6); g.fill();
          g.fillStyle = pal[1]; g.fillRect(0, H * 0.6, W, H * 0.4); g.fillStyle = '#ffd166'; g.beginPath(); g.arc(W * 0.78, H * 0.22, 9, 0, 7); g.fill();
        } else {
          for (var i = 0; i < 9; i++) {
            g.fillStyle = pal[Math.floor(r() * pal.length)];
            if (r() < 0.5) { g.beginPath(); g.arc(r() * W, r() * H, 6 + r() * 22, 0, 7); g.fill(); } else g.fillRect(r() * W, r() * H, 10 + r() * 40, 10 + r() * 40);
          }
        }
      }, 96, null, 128) });
    });

    // ---------- 合併幾何（地板、牆面各一個 mesh，畫起來快）----------
    function Quads() {
      var P = [], N = [], U = [], I = [], n = 0;
      return {
        quad: function (vs, nrm, uvs) {
          vs.forEach(function (v, i) { P.push(v[0], v[1], v[2]); N.push(nrm[0], nrm[1], nrm[2]); U.push(uvs[i][0], uvs[i][1]); });
          I.push(n, n + 1, n + 2, n, n + 2, n + 3); n += 4;
        },
        mesh: function (mat) {
          if (!n) return null;
          var g = new THREE.BufferGeometry();
          g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3)); g.setAttribute('normal', new THREE.Float32BufferAttribute(N, 3));
          g.setAttribute('uv', new THREE.Float32BufferAttribute(U, 2)); g.setIndex(I); g.computeBoundingSphere(); g.computeBoundingBox();
          var m = new THREE.Mesh(g, mat); m.castShadow = true; m.receiveShadow = true; return m;
        }
      };
    }
    // 烘焙器：把一堆小零件（窗框、門框、插座、桌上小物……）照材質合併成一個 mesh，細節變多但 draw call 幾乎不變。
    // add(材質, 幾何, 世界矩陣, 顏色)：材質有 vertexColors 時用「顏色」當頂點色（很多顏色共用一個材質＝一次畫完）
    function Baker() {
      var B = [];
      function bucket(mat) { for (var i = 0; i < B.length; i++) if (B[i].mat === mat) return B[i]; var b = { mat: mat, list: [] }; B.push(b); return b; }
      return {
        add: function (mat, geo, m4, col, tmp) { bucket(mat).list.push([geo, m4.clone(), col, tmp]); },
        group: function (g) {                  // 把整個 Group 的 mesh 收進來（暫時的幾何收完就丟）
          g.updateMatrixWorld(true);
          g.traverse(function (o) { if (o.isMesh) bucket(o.material).list.push([o.geometry, o.matrixWorld.clone(), o.userData.col, true]); });
        },
        build: function (parent, cast) {
          var made = [];
          B.forEach(function (b) {
            var pos = [], nor = [], uv = [], col = [], n = 0, vc = !!b.mat.vertexColors, c3 = new THREE.Color();
            b.list.forEach(function (it) {
              var g = it[0].index ? it[0].toNonIndexed() : it[0].clone(); g.applyMatrix4(it[1]);
              var cnt = g.attributes.position.count; pos.push(g.attributes.position.array); nor.push(g.attributes.normal.array);
              uv.push(g.attributes.uv ? g.attributes.uv.array : new Float32Array(cnt * 2));
              if (vc) { c3.set(it[2] || '#ffffff'); var ca = new Float32Array(cnt * 3); for (var k = 0; k < cnt; k++) { ca[k * 3] = c3.r; ca[k * 3 + 1] = c3.g; ca[k * 3 + 2] = c3.b; } col.push(ca); }
              n += cnt; g.dispose(); if (it[3]) it[0].dispose();
            });
            if (!n) return;
            function cat(arrs, k) { var out = new Float32Array(n * k), o = 0; arrs.forEach(function (a) { out.set(a, o); o += a.length; }); return out; }
            var geo = new THREE.BufferGeometry();
            geo.setAttribute('position', new THREE.BufferAttribute(cat(pos, 3), 3)); geo.setAttribute('normal', new THREE.BufferAttribute(cat(nor, 3), 3));
            geo.setAttribute('uv', new THREE.BufferAttribute(cat(uv, 2), 2)); if (vc) geo.setAttribute('color', new THREE.BufferAttribute(cat(col, 3), 3));
            geo.computeBoundingSphere();
            var m = new THREE.Mesh(geo, b.mat); m.castShadow = !!cast; m.receiveShadow = true; parent.add(m); made.push(m);
          });
          B = []; return made;
        }
      };
    }
    function hquad(Q, x, z, y, s) {           // 水平面（朝上）
      var x0 = x - s / 2, x1 = x + s / 2, z0 = z - s / 2, z1 = z + s / 2;
      Q.quad([[x0, y, z1], [x1, y, z1], [x1, y, z0], [x0, y, z0]], [0, 1, 0], [[x0 / 2, -z1 / 2], [x1 / 2, -z1 / 2], [x1 / 2, -z0 / 2], [x0 / 2, -z0 / 2]]);
    }
    function vquad(Q, cx, cz, nx, nz, y0, y1, uScale) {   // 垂直牆面：中心 (cx, cz)、法線 (nx, nz)、寬 1
      var tx = nz, tz = -nx, us = uScale || 1;
      var a = [cx - tx / 2, y0, cz - tz / 2], b = [cx + tx / 2, y0, cz + tz / 2], c = [cx + tx / 2, y1, cz + tz / 2], d = [cx - tx / 2, y1, cz - tz / 2];
      var u0 = (cx * tx + cz * tz - 0.5) * us, u1 = u0 + us;
      Q.quad([a, b, c, d], [nx, 0, nz], [[u0, y0 * us], [u1, y0 * us], [u1, y1 * us], [u0, y1 * us]]);
    }

    // ---------- 家具（Kenney OBJ）----------
    var objCache = {};
    function mtlColors(text) {
      var out = {}, cur = null;
      (text || '').split('\n').forEach(function (l) {
        var p = l.trim().split(/\s+/);
        if (p[0] === 'newmtl') cur = p[1];
        else if (p[0] === 'Kd' && cur) out[cur] = new THREE.Color(+p[1], +p[2], +p[3]);
      });
      return out;
    }
    function furniture(name) {
      if (!objCache[name]) {
        var a = assets.furniture[name]; if (!a) return null;
        var g = new L.OBJLoader().parse(a.obj), colors = mtlColors(a.mtl);
        g.traverse(function (o) {
          if (!o.isMesh) return;
          var ms = Array.isArray(o.material) ? o.material : [o.material];
          var nm = ms.map(function (m) {
            var col = colors[m.name] || new THREE.Color('#cccccc');
            var glass = /glass|screen/i.test(m.name), metal = /metal|chrome/i.test(m.name);
            return new THREE.MeshStandardMaterial({ color: col, roughness: glass ? 0.1 : (metal ? 0.3 : 0.7), metalness: metal ? 0.6 : 0 });
          });
          o.material = Array.isArray(o.material) ? nm : nm[0]; o.castShadow = o.receiveShadow = true;
        });
        g.scale.setScalar(KS);
        var box = new THREE.Box3().setFromObject(g), c = box.getCenter(new THREE.Vector3());
        var wrap = new THREE.Group(); g.position.set(-c.x, -box.min.y, -c.z); wrap.add(g);
        wrap.userData.size = box.getSize(new THREE.Vector3());
        objCache[name] = wrap;
      }
      var inst = objCache[name].clone(true);
      inst.traverse(function (o) { if (o.isMesh) o.material = Array.isArray(o.material) ? o.material.map(function (m) { return m.clone(); }) : o.material.clone(); });
      inst.userData.size = objCache[name].userData.size;
      return inst;
    }
    // 一件家具：放大到填滿它佔的格子（寬 span 格、深約 0.9 格），背面貼牆、正面朝房間
    function placeFurniture(f) {
      var spec = FURN_MODELS[f[2]] || FURN_MODELS.cabinet, names = spec[0], turn = spec[1] || 0;
      var base = furniture(names[0]); if (!base) return null;
      var sz = base.userData.size, w = turn ? sz.z : sz.x, d = turn ? sz.x : sz.z;
      var s = Math.min(f[4] * 0.92 / w, 0.86 / d, 2.6);
      var sy = Math.max(1, Math.min(2.4, (REAL_H[f[2]] || 0.9) * U / (sz.y * s)));     // 拉到真實高度
      var g = new THREE.Group(), inner = new THREE.Group(); g.add(inner);
      base.scale.set(s, s * sy, s); base.rotation.y = turn; inner.add(base);
      var yy = sz.y * s * sy * 0.98;
      names.slice(1).forEach(function (n) { var t = furniture(n); if (!t) return; t.scale.setScalar(s * 0.9 * Math.sqrt(sy)); t.position.y = yy; inner.add(t); });
      var back = DIRS4[f[3]], fx = -back[0], fz = -back[1];
      var cx = f[0] + (f[4] === 2 ? f[5] / 2 : 0), cz = f[1] + (f[4] === 2 ? f[6] / 2 : 0);
      var depth = d * s;
      g.position.set(cx - fx * (0.5 - depth / 2 - 0.01), 0, cz - fz * (0.5 - depth / 2 - 0.01));
      g.rotation.y = Math.atan2(fx, fz);
      // 接地陰影（假的環境光遮蔽）
      var blob = new THREE.Mesh(new THREE.PlaneGeometry(f[4] * 0.98, 0.98), contactMat); blob.rotation.x = -Math.PI / 2;
      blob.position.set(f[0] + (f[4] === 2 ? f[5] / 2 : 0), 0.003, f[1] + (f[4] === 2 ? f[6] / 2 : 0));
      blob.rotation.z = -Math.atan2(fx, fz); staticGroup.add(blob);
      g.userData.furn = true;
      g.userData.top = { h: sz.y * s * sy, w: w * s, d: depth, key: f[2], seed: f[0] * 31 + f[1] * 7 };   // 桌面高度、寬、深（擺小物用）
      return g;
    }

    // ---------- 寵物（Quaternius GLB，有走路動畫）----------
    var petSrc = {}, gltf = new L.GLTFLoader();
    function b64buf(b64) { var bin = atob(b64), u = new Uint8Array(bin.length); for (var i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); return u.buffer; }
    await Promise.all(['cat', 'dog'].map(function (k) {
      if (!assets.pets[k]) return null;
      return new Promise(function (ok) { gltf.parse(b64buf(assets.pets[k]), '', function (g) { petSrc[k] = g; ok(); }, function () { ok(); }); });
    }));
    var brainSrc = {};                 // 義大利 brainrot 角色（有檔案才有；見 assets/3d/LICENSE.md）
    await Promise.all(Object.keys(assets.brainrot || {}).map(function (k) {
      return new Promise(function (ok) { gltf.parse(b64buf(assets.brainrot[k]), '', function (g) { brainSrc[k] = g; ok(); }, function () { ok(); }); });
    }));
    function makePet(kind) {
      var src = petSrc[kind]; if (!src) return null;
      // 有骨架的模型要用「套上骨架後」的外框量大小（Box3.setFromObject 會量錯，貓會被縮到看不見）
      var model = L.clone(src.scene), box = new THREE.Box3(), tb = new THREE.Box3();
      model.updateMatrixWorld(true);
      model.traverse(function (o) { if (o.isSkinnedMesh) { o.skeleton.update(); o.computeBoundingBox(); box.union(tb.copy(o.boundingBox).applyMatrix4(o.matrixWorld)); } });
      if (box.isEmpty()) box.setFromObject(model);
      var size = box.getSize(new THREE.Vector3());
      var s = (kind === 'cat' ? 0.3 : 0.48) * U / Math.max(size.y, 0.001);    // 貓約 30 公分高、狗約 48 公分
      model.scale.setScalar(s); model.position.y = -box.min.y * s;
      model.traverse(function (o) { if (o.isMesh) { o.castShadow = true; o.frustumCulled = false; } });
      // 迷因演出用：pivot 放在後腳附近（站起來、坐下都以後腳為軸）；找出前後腳、頭的骨頭（GLTFLoader 會把 "FrontLeg.L" 的點拿掉）
      var hz = (box.min.z + (box.max.z - box.min.z) * 0.2) * s, pv = new THREE.Group(), bones = {};
      pv.position.z = hz; model.position.z = -hz; pv.add(model);
      model.updateMatrixWorld(true);
      model.traverse(function (o) { if (o.isBone) bones[o.name.replace(/[.\s_]/g, '')] = o; });
      function leg(n) { var b = bones[n]; if (!b) return null; var w = model.worldToLocal(b.getWorldPosition(new THREE.Vector3())); return { o: b, side: w.x > 0 ? -1 : 1 }; }
      var g = new THREE.Group(); g.add(pv);
      var blob = new THREE.Mesh(new THREE.PlaneGeometry(kind === 'cat' ? 0.7 : 1.0, kind === 'cat' ? 1.0 : 1.4), contactMat);
      blob.rotation.x = -Math.PI / 2; blob.position.y = 0.004; g.add(blob);
      var mixer = new THREE.AnimationMixer(model), acts = {};
      src.animations.forEach(function (c) { acts[c.name.split('|').pop().toLowerCase()] = mixer.clipAction(c); });
      var idle = acts.idle || acts.idle_eating || acts.eating || src.animations[0] && mixer.clipAction(src.animations[0]);
      var walk = acts.walk || acts.gallop || acts.run || idle;
      if (idle) idle.play();
      return { g: g, mixer: mixer, idle: idle, walk: walk, target: null, kind: kind, hop: 0, model: model, pivot: pv, hz: hz,
               h: (kind === 'cat' ? 0.3 : 0.48) * U, head: bones.Head || null, act: null,
               legs: ['FrontLegL', 'FrontLegR'].map(leg).filter(Boolean), back: ['BackLegL', 'BackLegR'].map(leg).filter(Boolean) };
    }

    // ---------- 程式產生的小物件 ----------
    function lego(seed) {
      var cols = ['#d62828', '#1d4ed8', '#f4c20d', '#16a34a'], g = new THREE.Group(), mat = M(cols[seed % 4], 0.25, { clearcoat: 0.6 });
      g.add(mesh(new THREE.BoxGeometry(0.18, 0.07, 0.09), mat, 0.035));
      for (var i = 0; i < 4; i++) { var st = mesh(new THREE.CylinderGeometry(0.018, 0.018, 0.02, 12), mat, 0.08); st.position.x = -0.0675 + i * 0.045; g.add(st); }
      g.rotation.y = seed * 0.7; return g;
    }
    var sockTex = canvasTex(function (g, S) { for (var i = 0; i < 8; i++) { g.fillStyle = i % 2 ? '#f1f1f1' : '#2f6fd6'; g.fillRect(i * S / 8, 0, S / 8, S); } }, 128);
    function sock() {
      var curve = new THREE.CatmullRomCurve3([new THREE.Vector3(-0.18, 0.04, 0), new THREE.Vector3(0.05, 0.04, 0), new THREE.Vector3(0.12, 0.04, 0.1), new THREE.Vector3(0.14, 0.04, 0.2)]);
      var g = new THREE.Group(); g.add(mesh(new THREE.TubeGeometry(curve, 24, 0.045, 10), M('#ffffff', 0.9, { map: sockTex })));
      g.rotation.y = 0.6; return g;
    }
    function cable(seed) {
      var r = rnd(seed + 5), pts = [];
      for (var i = 0; i <= 6; i++) pts.push(new THREE.Vector3(-0.42 + i * 0.14, 0.015, (r() - 0.5) * 0.4));
      var g = new THREE.Group(); g.add(mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 60, 0.012, 8), M('#1b1b1b', 0.4)));
      var plug = mesh(new THREE.BoxGeometry(0.07, 0.04, 0.05), M('#f4f4f4', 0.3), 0.02); plug.position.x = 0.46; plug.position.z = pts[6].z; g.add(plug);
      return g;
    }
    function poop() {
      var g = new THREE.Group(), mat = M('#5b3a1e', 0.35, { clearcoat: 0.8 });
      [[0.1, 0.035, 0.03], [0.075, 0.03, 0.085], [0.05, 0.025, 0.13]].forEach(function (p) {
        var t = mesh(new THREE.TorusGeometry(p[0], p[1], 10, 24), mat, p[2]); t.rotation.x = Math.PI / 2; g.add(t);
      });
      g.add(mesh(new THREE.ConeGeometry(0.035, 0.07, 12), mat, 0.18)); return g;
    }
    function puddle() {
      var m = new THREE.Mesh(new THREE.CircleGeometry(0.38, 40), M('#8fc8ea', 0.03, { transparent: true, opacity: 0.6, clearcoat: 1, metalness: 0.1 }));
      m.rotation.x = -Math.PI / 2; m.scale.set(1, 0.7, 1); m.position.y = 0.006; m.receiveShadow = true; return m;
    }
    var holeTex = canvasTex(function (g, S) {
      var r = rnd(9), c = S / 2;
      g.fillStyle = 'rgba(0,0,0,0)'; g.clearRect(0, 0, S, S);
      g.strokeStyle = 'rgba(40,25,15,0.8)'; g.lineWidth = 3;
      for (var k = 0; k < 9; k++) { var a = r() * 6.28; g.beginPath(); g.moveTo(c + Math.cos(a) * S * 0.33, c + Math.sin(a) * S * 0.33); g.lineTo(c + Math.cos(a + 0.2) * S * 0.47, c + Math.sin(a + 0.2) * S * 0.47); g.stroke(); }
      g.beginPath();
      for (var i = 0; i <= 24; i++) { var t = i / 24 * 6.283, rr = S * (0.32 + r() * 0.06); g[i ? 'lineTo' : 'moveTo'](c + Math.cos(t) * rr, c + Math.sin(t) * rr); }
      var gr = g.createRadialGradient(c, c, 2, c, c, S * 0.38); gr.addColorStop(0, '#000'); gr.addColorStop(0.75, '#0b0705'); gr.addColorStop(1, '#3a2716');
      g.fillStyle = gr; g.fill(); g.strokeStyle = '#5c4027'; g.lineWidth = 4; g.stroke();
    }, 256);
    function hole(seed) {
      var g = new THREE.Group(), r = rnd(seed + 3);
      var d = new THREE.Mesh(new THREE.PlaneGeometry(1.0, 1.0), new THREE.MeshBasicMaterial({ map: holeTex, transparent: true, depthWrite: false }));
      d.rotation.x = -Math.PI / 2; d.position.y = 0.005; g.add(d);
      for (var i = 0; i < 6; i++) {                     // 破掉的地板碎片
        var a = i / 6 * 6.28 + r(), ch = mesh(new THREE.BoxGeometry(0.1 + r() * 0.08, 0.025, 0.06 + r() * 0.05), M('#9c7a55', 0.8));
        ch.position.set(Math.cos(a) * 0.43, 0.012, Math.sin(a) * 0.43); ch.rotation.set(r() * 0.4, a, r() * 0.4); g.add(ch);
      }
      var cone = new THREE.Group(), om = M('#ff6b1a', 0.5);                // 三角錐
      cone.add(mesh(new THREE.BoxGeometry(0.2, 0.02, 0.2), om, 0.01));
      cone.add(mesh(new THREE.ConeGeometry(0.075, 0.3, 20), om, 0.17));
      var band = mesh(new THREE.CylinderGeometry(0.047, 0.058, 0.05, 20), M('#ffffff', 0.4), 0.17); cone.add(band);
      cone.position.set(0.4, 0, -0.4); g.add(cone);
      return g;
    }
    function banana() {
      var g = new THREE.Group(), yel = M('#f6d743', 0.45), brn = M('#6b4b1f', 0.7);
      for (var i = 0; i < 4; i++) {
        var p = new THREE.Group(), leaf = mesh(new THREE.SphereGeometry(0.09, 14, 8), yel); leaf.scale.set(0.5, 0.18, 1.5); leaf.position.z = 0.12; p.add(leaf);
        var tip = mesh(new THREE.SphereGeometry(0.02, 8, 6), brn); tip.position.z = 0.25; p.add(tip);
        p.rotation.y = i * Math.PI / 2 + 0.3; p.position.y = 0.02; p.rotation.x = -0.15; g.add(p);
      }
      g.add(mesh(new THREE.CylinderGeometry(0.03, 0.04, 0.08, 10), yel, 0.05));
      return g;
    }
    function toolbox() {
      var g = new THREE.Group(), body = new THREE.Group();
      body.add(mesh(new THREE.BoxGeometry(0.34, 0.15, 0.18), M('#d62828', 0.35, { clearcoat: 0.8 }), 0.075));
      body.add(mesh(new THREE.BoxGeometry(0.35, 0.02, 0.19), M('#9b1c1c', 0.4), 0.15));
      var h = mesh(new THREE.TorusGeometry(0.07, 0.012, 8, 20, Math.PI), M('#222', 0.3, { metalness: 0.6 }), 0.16); body.add(h);
      [-0.1, 0.1].forEach(function (x) { var l = mesh(new THREE.BoxGeometry(0.03, 0.04, 0.01), M('#d0d0d0', 0.2, { metalness: 0.9 }), 0.13); l.position.set(x, 0.13, 0.095); body.add(l); });
      var ring = new THREE.Mesh(new THREE.RingGeometry(0.28, 0.36, 40), new THREE.MeshBasicMaterial({ color: '#7CFC9A', transparent: true, opacity: 0.6, toneMapped: false, side: THREE.DoubleSide }));
      ring.rotation.x = -Math.PI / 2; ring.position.y = 0.01; g.add(ring, body);
      g.userData.anim = function (t) { body.position.y = 0.08 + Math.sin(t * 3) * 0.04; body.rotation.y = t * 1.5; ring.material.opacity = 0.35 + Math.sin(t * 4) * 0.25; };
      return g;
    }
    function roach() {
      var g = new THREE.Group(), shell = M('#4a2511', 0.25, { clearcoat: 1 }), legM = M('#2b1508', 0.6);
      var b = mesh(new THREE.SphereGeometry(0.06, 14, 10), shell, 0.035); b.scale.set(0.75, 0.45, 1.5); g.add(b);
      var hd = mesh(new THREE.SphereGeometry(0.028, 10, 8), legM, 0.03); hd.position.z = -0.095; g.add(hd);
      var legs = [];
      for (var i = 0; i < 6; i++) {
        var side = i < 3 ? 1 : -1, leg = mesh(new THREE.CylinderGeometry(0.004, 0.004, 0.09, 4), legM);
        leg.position.set(side * 0.05, 0.02, -0.04 + (i % 3) * 0.045); leg.rotation.z = side * 1.1; g.add(leg); legs.push(leg);
      }
      [-1, 1].forEach(function (s) { var an = mesh(new THREE.CylinderGeometry(0.002, 0.002, 0.16, 4), legM); an.position.set(s * 0.025, 0.05, -0.17); an.rotation.set(1.2, 0, s * 0.35); g.add(an); });
      g.userData.anim = function (t) { legs.forEach(function (l, i) { l.rotation.x = Math.sin(t * 30 + i) * 0.5; }); };
      return g;
    }
    var dirtMat = M('#6b4f35', 0.95), crumbGeo = new THREE.DodecahedronGeometry(0.035, 0);
    var smudge = canvasTex(function (g, S) { var gr = g.createRadialGradient(S / 2, S / 2, 4, S / 2, S / 2, S / 2); gr.addColorStop(0, 'rgba(90,65,40,.55)'); gr.addColorStop(1, 'rgba(90,65,40,0)'); g.fillStyle = gr; g.fillRect(0, 0, S, S); }, 128);
    var smudgeMat = new THREE.MeshStandardMaterial({ map: smudge, transparent: true, depthWrite: false });
    var smudgeGeo = new THREE.PlaneGeometry(0.75, 0.75), crumbCache = {};
    function dirt(seed) {
      var key = seed % 6, g = new THREE.Group();
      if (!crumbCache[key]) {
        var r = rnd(key + 1), list = [];
        for (var i = 0; i < 9; i++) { var t = new THREE.Object3D(); t.scale.setScalar(0.5 + r() * 0.9); t.position.set((r() - 0.5) * 0.45, 0.015, (r() - 0.5) * 0.45); t.rotation.set(r() * 3, r() * 3, 0); list.push([crumbGeo, t]); }
        crumbCache[key] = mergeParts(list);
      }
      var sm = new THREE.Mesh(smudgeGeo, smudgeMat); sm.rotation.x = -Math.PI / 2; sm.position.y = 0.004; g.add(sm);
      var c = new THREE.Mesh(crumbCache[key], dirtMat); c.receiveShadow = true; c.rotation.y = (seed % 7) * 0.9; g.add(c);
      g.userData.shared = true;          // 幾何是共用的：換關時不要 dispose
      return g;
    }
    function dock() {
      var g = new THREE.Group(), body = M('#e9ecef', 0.35, { clearcoat: 0.5 });
      g.add(mesh(new THREE.BoxGeometry(0.5, 0.025, 0.32), M('#cfd4d9', 0.6), 0.012));
      var back = mesh(new THREE.BoxGeometry(0.46, 0.2, 0.1), body, 0.11); back.position.z = 0.13; g.add(back);
      var led = new THREE.Mesh(new THREE.BoxGeometry(0.2, 0.015, 0.01), new THREE.MeshStandardMaterial({ color: '#22c55e', emissive: '#22c55e', emissiveIntensity: 2 }));
      led.position.set(0, 0.17, 0.077); g.add(led);
      [-0.08, 0.08].forEach(function (x) { var c = mesh(new THREE.BoxGeometry(0.05, 0.01, 0.08), M('#c0c4c8', 0.2, { metalness: 0.9 }), 0.03); c.position.set(x, 0.03, 0.02); g.add(c); });
      return g;
    }

    // ---------- 笨笨：模型在 makeBot（主畫面封面 title3d.js 也用同一個）----------
    var RB = makeBot(THREE, KIT, renderer.shadowMap.enabled);
    var robot = RB.robot, body = RB.body, shell = RB.shell, shellMat = RB.shellMat, lidMat = RB.lidMat, ringMat = RB.ringMat, lidar = RB.lidar,
        fireLight = RB.fireLight, robotBlob = RB.robotBlob, drawFace = RB.drawFace, brushes = RB.brushes, robotFine = RB.robotFine,
        LED_GREEN = RB.LED_GREEN, LED_AMBER = RB.LED_AMBER, LED_RED = RB.LED_RED, ledMat = RB.ledMat, glowMat = RB.glowMat, floorGlow = RB.floorGlow,
        floorGlowMat = RB.floorGlowMat, headlight = RB.headlight, face = RB.face;
    scene.add(robot);
    var PARTS = body.children.slice();
    PARTS.forEach(function (p) { p.userData.home = { pos: p.position.clone(), quat: p.quaternion.clone() }; });
    function spriteTex(text) {
      return canvasTex(function (g, S) {
        g.fillStyle = '#222'; g.textAlign = 'center'; g.textBaseline = 'middle';
        g.font = "bold 80px 'Apple Color Emoji','Segoe UI Emoji','Noto Color Emoji','PingFang TC',sans-serif"; g.fillText(text, S / 2, S / 2 + 4);
      }, 128);
    }
    var texCache = {};
    function sprite(text, scale) {
      texCache[text] = texCache[text] || spriteTex(text);
      var s = new THREE.Sprite(new THREE.SpriteMaterial({ map: texCache[text], depthWrite: false })); s.scale.set(scale, scale, 1); return s;
    }
    // 迷因反應圖：頭上飄一張圖（id 由 Python 的 pick_meme 算好放在 robot.meme；圖在素材包 assets.memes 只送一次）。
    // 不受光照、不做色調映射 → 暗關卡／夜間模式也一樣亮（影片拿來當 jump scare）。每個 id 只做一次貼圖。
    // v9：頭上不再飄 emoji（🤔/😎…），改飄迷因圖；🚫 禁區標示仍用 sprite()。
    var MEME_SIZE = 0.55, memeImgs = {}, memeTex = {}, memeId = null;
    var memeSpr = new THREE.Sprite(new THREE.SpriteMaterial({ depthWrite: false, toneMapped: false, transparent: true }));
    memeSpr.position.y = 0.78; memeSpr.renderOrder = 20; memeSpr.visible = false; memeSpr.scale.set(MEME_SIZE, MEME_SIZE, 1); robot.add(memeSpr);
    function memeCanvasTex(img) {          // 圓角方框：細深色外框＋粗白邊＋圖
      return canvasTex(function (g, S) {
        function rr(x, y, w, h, r) { g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath(); }
        var o = 6, b = 22;
        rr(o, o, S - 2 * o, S - 2 * o, 40); g.fillStyle = '#fff'; g.fill(); g.lineWidth = 6; g.strokeStyle = 'rgba(20,20,20,0.75)'; g.stroke();
        g.save(); rr(o + b, o + b, S - 2 * (o + b), S - 2 * (o + b), 24); g.clip();
        g.drawImage(img, o + b, o + b, S - 2 * (o + b), S - 2 * (o + b)); g.restore();
      }, 256);
    }
    function showMeme(id) {                // 換圖＋彈出動畫（只有 id 變了才會走到這裡）
      memeSpr.material.map = memeTex[id]; memeSpr.material.needsUpdate = true; memeSpr.visible = true;
      memeSpr.userData.memeId = id; memeSpr.scale.set(0.01, 0.01, 1);
      addTween(0.25, function (k) { var s = MEME_SIZE * (1 + 2.2 * Math.pow(k - 1, 3) + 1.2 * Math.pow(k - 1, 2)); memeSpr.scale.set(s, s, 1); });   // memePop：back-out 彈一下
      lastActive = performance.now();
    }
    function setMeme(id) {
      id = id || null;
      if (id === memeId) return;           // 迷因沒變就不要重傳貼圖、也不要重播動畫
      memeId = id;
      if (!id || !(assets.memes && assets.memes[id])) { memeSpr.visible = false; memeSpr.userData.memeId = null; return; }
      if (memeTex[id]) { showMeme(id); return; }
      memeSpr.visible = false; memeSpr.userData.memeId = null;    // 圖還沒解碼好：先不顯示，onload 時如果還是這張才秀
      if (memeImgs[id]) return;
      var img = new Image(); memeImgs[id] = img;
      img.onload = function () { memeTex[id] = memeCanvasTex(img); if (memeId === id) showMeme(id); };
      img.src = assets.memes[id];
    }
    var riderCat = null;

    // ---------- 粒子（煙、火花、灰塵）----------
    var softTex = canvasTex(function (g, S) {
      var gr = g.createRadialGradient(S / 2, S / 2, 0, S / 2, S / 2, S / 2); gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(0.5, 'rgba(255,255,255,0.45)'); gr.addColorStop(1, 'rgba(255,255,255,0)');
      g.fillStyle = gr; g.fillRect(0, 0, S, S);
    }, 64);
    var parts = [];
    function emit(o) {          // o: pos, vel, color, size0, size1, life, alpha, add(=發光), grav, drag
      var m = new THREE.SpriteMaterial({ map: softTex, color: o.color || '#888', transparent: true, depthWrite: false, opacity: o.alpha || 0.6,
                                         blending: o.add ? THREE.AdditiveBlending : THREE.NormalBlending, toneMapped: !o.add });
      var s = new THREE.Sprite(m); s.position.copy(o.pos); s.scale.setScalar(o.size0 || 0.2);
      s.userData = { v: o.vel || new THREE.Vector3(), life: 0, max: o.life || 1.5, s0: o.size0 || 0.2, s1: o.size1 || 0.6, a: o.alpha || 0.6, g: o.grav || 0, drag: o.drag || 0 };
      scene.add(s); parts.push(s);
      if (parts.length > Q.parts) { var old = parts.shift(); scene.remove(old); old.material.dispose(); }
    }
    function V(x, y, z) { return new THREE.Vector3(x, y, z); }
    function rr(a) { return (Math.random() - 0.5) * 2 * a; }
    function smokePuff(p, dark, big) {
      emit({ pos: p.clone().add(V(rr(0.08), 0, rr(0.08))), vel: V(rr(0.08), 0.35 + Math.random() * 0.25, rr(0.08)), color: dark ? '#2b2b2b' : '#6b6b6b',
             size0: big ? 0.3 : 0.12, size1: big ? 1.4 : 0.7, life: big ? 2.8 : 2.0, alpha: dark ? 0.7 : 0.5, drag: 0.4 });
    }
    function sparks(p, n, col, speed) {
      for (var i = 0; i < n; i++) emit({ pos: p.clone(), vel: V(rr(1), Math.random() * 1.2 + 0.3, rr(1)).multiplyScalar(speed || 1.6), color: col || '#ffd27a',
                                         size0: 0.05, size1: 0.01, life: 0.5 + Math.random() * 0.4, alpha: 1, add: true, grav: 4 });
    }
    function dust(p, n) {
      for (var i = 0; i < n; i++) emit({ pos: p.clone().add(V(rr(0.15), 0.03, rr(0.15))), vel: V(rr(0.5), Math.random() * 0.3, rr(0.5)), color: '#c8b8a0',
                                         size0: 0.08, size1: 0.35, life: 0.8, alpha: 0.5, drag: 1.5 });
    }

    // ---------- 狀態 ----------
    var fine = quality !== 'low';            // 細節（門框、插座、小物、笨笨的小零件）要不要做；每次重建靜態場景時更新
    var staticGroup = new THREE.Group(), wallGroup = new THREE.Group(), decor = new THREE.Group(), ceilGroup = new THREE.Group();
    var dynGroup = new THREE.Group(), roomGroup = new THREE.Group(), fxGroup = new THREE.Group();
    wallGroup.add(decor); scene.add(staticGroup, wallGroup, ceilGroup, dynGroup, roomGroup, fxGroup);
    var staticKey = '', fogBoxes = {}, wallMeshes = [], furnGroups = [], lamps = [], fans = [], pets = { cat: [], dog: [], roach: [] };
    var dynObjs = {}, prevDirt = {}, roomBox = {}, roomAt = {}, house = { w: 1, h: 1 }, forbKey = '';
    var target = { x: 0, z: 0, f: 0 }, first = true, driving = false, vac = false, dmg = 0, wrecked = false, motion = Motion();
    var cam = 'follow', yaw = 0.6, dist = 0, cut = 1, center = new THREE.Vector3(), camPos = new THREE.Vector3(), camLook = new THREE.Vector3();
    var dark = false, night = false, thinking = false, gid = null, lastFx = 0, overState = '', levelAt = performance.now();
    var bump = { off: new THREE.Vector3(), from: new THREE.Vector3(), to: new THREE.Vector3(), t0: 0, dur: 1, pending: null, at: null, squash: 0 };
    var spin = { t0: 0, dur: 0, amt: 0 }, shake = { amp: 0, t0: 0, dur: 1 }, override = null, tweens = [], debris = [], quakeT = 0;
    var trail = null, collidables = [], raycaster = new THREE.Raycaster();

    function addTween(dur, fn, done) { tweens.push({ t0: performance.now(), dur: dur * 1000, fn: fn, done: done }); }
    function later(sec, fn) { addTween(sec, function () {}, fn); }

    // ---------- 🐱 迷因演出（貓迷因＋後室＋義大利 brainrot）：Python 的 CatMemeTracker 決定演什麼，這裡只負責演 ----------
    // 狀態裡的 robot.acts＝[[id, seq], ...]：只演 seq 比上次看到的大的（剛打開畫面時不補演舊的）。
    var CAT_ACTS = { clap: 2.2, oiia: 2.2, huh: 1.6, sad_violin: 4.2, maxwell: 3.8, banana_cat: 3.2, scream_cat: 1.1 };   // 秒
    var TUNG_IDLE_MS = 20000;                 // 🌙 夜間（或暗的關卡）＋笨笨 20 秒沒動 → Tung Tung Tung Sahur（memes.TUNG_IDLE_S）
    var actSeq = null, actTurn = null, actLog = [], BRM = null, live = {}, idleSince = performance.now();
    var AX = new THREE.Vector3(1, 0, 0), AZ = new THREE.Vector3(0, 0, 1);
    var q1 = new THREE.Quaternion(), q2 = new THREE.Quaternion(), q3 = new THREE.Quaternion(), v1 = new THREE.Vector3();
    function allCats() { return pets.cat.concat(riderCat ? [riderCat] : []); }
    function inout(t, D, a, b) { return t < a ? ease(t / a) : t > D - b ? ease(Math.max(0, (D - t) / b)) : 1; }
    // 轉骨頭：axis 是貓模型自己的座標軸（+z 前、+y 上、+x 側邊）。要在 mixer.update 之後做，下一幀更新前 unbend 還原
    function bend(p, bone, axis, ang) {
      if (!bone || !ang) return;
      (p.bent = p.bent || []).push({ o: bone, q: bone.quaternion.clone() });
      p.model.getWorldQuaternion(q1); bone.parent.getWorldQuaternion(q2);
      v1.copy(axis).applyQuaternion(q1).applyQuaternion(q2.invert()).normalize();
      bone.quaternion.premultiply(q3.setFromAxisAngle(v1, ang));
    }
    function unbend(p) { if (!p.bent) return; for (var i = p.bent.length - 1; i >= 0; i--) p.bent[i].o.quaternion.copy(p.bent[i].q); p.bent = null; }
    function stepPet(p, dt, now) { unbend(p); if (p.mixer) p.mixer.update(dt); if (p.act) poseCat(p, now); }
    function endCatAct(p) {
      if (!p.act) return;
      if (/^(oiia|sad_violin|maxwell)$/.test(p.act.kind)) p.g.rotation.y = p.act.baseY;
      p.pivot.rotation.set(0, 0, 0); p.pivot.position.set(0, 0, p.hz); unbend(p); p.act = null;
    }
    function catAct(kind) {
      var dur = CAT_ACTS[kind], cats = allCats(), now = performance.now();
      if (!dur || !cats.length) return false;                 // 沒有貓就不演（也不出聲）
      cats.forEach(function (p) { endCatAct(p); p.act = { kind: kind, t0: now, dur: dur, baseY: p.g.rotation.y, tear: 0 }; });
      addTween(dur + 0.05, function () {});                    // 演出期間一直重畫（不進閒置省電）
      return true;
    }
    function poseCat(p, now) {
      var a = p.act, t = (now - a.t0) / 1000, D = a.dur, P = p.pivot, H = p.h, u;
      if (t >= D) { endCatAct(p); return; }
      P.rotation.set(0, 0, 0); P.position.set(0, 0, p.hz);
      if (a.kind === 'clap') {                                 // 黑貓拍手：以後腳為軸站起來，前腳一開一合
        u = inout(t, D, 0.4, 0.45); P.rotation.x = -1.3 * u;
        var c = 0; CLAP_AT.forEach(function (tc) { c = Math.max(c, Math.exp(-Math.pow((t - tc) / 0.07, 2))); });
        p.legs.forEach(function (l) { bend(p, l.o, AX, -0.6 * u); bend(p, l.o, AZ, l.side * u * (-0.35 + 0.8 * c)); });
      } else if (a.kind === 'oiia') {                          // 原地加速→減速轉 6 圈
        p.g.rotation.y = a.baseY + Math.PI * 12 * ease(t / D);
        P.position.y = H * 0.08 * Math.abs(Math.sin(t * 14)) * (1 - t / D);
      } else if (a.kind === 'huh') {                           // 歪頭 25°＋往前傾
        u = inout(t, D, 0.18, 0.35); P.rotation.z = 0.44 * u; P.rotation.x = 0.12 * u; bend(p, p.head, AZ, 0.3 * u);
      } else if (a.kind === 'sad_violin') {                    // 坐下、轉頭看笨笨、低頭
        u = inout(t, D, 0.5, 0.6);
        if (!p.rider) {
          p.g.getWorldPosition(v1);
          var dy = Math.atan2(robot.position.x - v1.x, robot.position.z - v1.z) - a.baseY;
          p.g.rotation.y = a.baseY + Math.atan2(Math.sin(dy), Math.cos(dy)) * u;
        }
        P.rotation.x = -0.45 * u; bend(p, p.head, AX, 0.35 * u);
      } else if (a.kind === 'maxwell') {                       // 跟著拍子上下彈、左右扭
        u = inout(t, D, 0.3, 0.4); var b = t / BEAT;
        P.position.y = H * 0.12 * u * Math.abs(Math.sin(Math.PI * b / 2));
        P.rotation.z = 0.2 * u * Math.sin(Math.PI * b / 2); p.g.rotation.y = a.baseY + 0.35 * u * Math.sin(Math.PI * b / 4);
        bend(p, p.head, AX, 0.25 * u * Math.sin(Math.PI * b));
      } else if (a.kind === 'banana_cat') {                    // 垂頭喪氣＋眼淚
        u = inout(t, D, 0.35, 0.5); P.rotation.x = 0.2 * u; bend(p, p.head, AX, 0.7 * u);
        if (p.head && u > 0.5 && now - a.tear > 110) {
          a.tear = now; p.head.getWorldPosition(v1);
          emit({ pos: v1.clone().add(V(rr(0.06), 0, rr(0.06))), vel: V(rr(0.15), 0.1, rr(0.15)), color: '#7cc7ff', size0: 0.045, size1: 0.02, life: 0.7, alpha: 0.9, grav: 3 });
        }
      } else if (a.kind === 'scream_cat') {                    // 嚇得跳起來、四腳打直張開
        u = inout(t, D, 0.08, 0.3);
        if (t < 0.55) P.position.y = H * 1.1 * Math.sin(Math.PI * t / 0.55);
        P.rotation.x = -0.15 * u;
        p.legs.concat(p.back).forEach(function (l) { bend(p, l.o, AZ, -l.side * 0.55 * u); });
      }
    }

    // 義大利 brainrot 角色：有 GLB（assets/3d/brainrot，CC BY 4.0）就用，沒有就用程式拼的簡單幾何（備案）
    function fitObj(obj, h, byMax) {
      obj.updateMatrixWorld(true);
      var box = new THREE.Box3(), tb = new THREE.Box3();
      obj.traverse(function (o) { if (o.isSkinnedMesh) { o.skeleton.update(); o.computeBoundingBox(); box.union(tb.copy(o.boundingBox).applyMatrix4(o.matrixWorld)); } });
      if (box.isEmpty()) box.setFromObject(obj);
      var size = box.getSize(new THREE.Vector3()), c = box.getCenter(new THREE.Vector3());
      var s = h / Math.max(byMax ? Math.max(size.x, size.y, size.z) : size.y, 0.001);
      obj.scale.multiplyScalar(s); obj.position.set(-c.x * s, -box.min.y * s, -c.z * s);
      obj.traverse(function (o) { if (o.isMesh) { o.castShadow = true; o.frustumCulled = false; } });
      return obj;
    }
    var FALLBACK = {
      tung_sahur: function () {
        var g = new THREE.Group(), wood = M('#a0703f', 0.8), dark = M('#3a2412', 0.8);
        g.add(mesh(new THREE.CylinderGeometry(0.35, 0.4, 2.1, 10), wood, 1.55));
        [-0.15, 0.15].forEach(function (x) {
          var lg = mesh(new THREE.CylinderGeometry(0.07, 0.07, 0.5, 6), wood, 0.25); lg.position.x = x; g.add(lg);
          var e = mesh(new THREE.SphereGeometry(0.09, 10, 8), M('#ffffff', 0.4), 2.2); e.position.set(x * 0.9, 2.2, 0.33); g.add(e);
          var pu = mesh(new THREE.SphereGeometry(0.045, 8, 6), M('#111111', 0.4)); pu.position.set(x * 0.9, 2.2, 0.41); g.add(pu);
        });
        var mo = mesh(new THREE.BoxGeometry(0.3, 0.05, 0.05), dark, 1.9); mo.position.z = 0.38; g.add(mo);
        [-1, 1].forEach(function (sx) { var arm = mesh(new THREE.CylinderGeometry(0.06, 0.06, 1.0, 6), wood, 1.5); arm.position.x = sx * 0.45; arm.rotation.z = sx * 0.3; g.add(arm); });
        var bat = mesh(new THREE.CylinderGeometry(0.05, 0.1, 1.1, 8), dark, 1.0); bat.position.set(0.65, 1.0, 0.15); bat.rotation.z = -0.5; g.add(bat); g.userData.bat = bat;
        return g;
      },
      tralalero: function () {
        var g = new THREE.Group(), blue = M('#3b82c4', 0.4), white = M('#f5f5f5', 0.5), legs = [];
        var body = mesh(new THREE.SphereGeometry(0.5, 16, 12), blue, 0.75); body.scale.set(0.6, 0.6, 1.6); g.add(body);
        var belly = mesh(new THREE.SphereGeometry(0.45, 14, 10), white, 0.68); belly.scale.set(0.55, 0.5, 1.45); g.add(belly);
        var fin = mesh(new THREE.ConeGeometry(0.15, 0.4, 8), blue, 1.2); fin.position.z = -0.1; g.add(fin);
        var tail = mesh(new THREE.ConeGeometry(0.2, 0.5, 8), blue, 0.8); tail.position.z = -0.95; tail.rotation.x = -Math.PI / 2; g.add(tail);
        [-0.12, 0.12].forEach(function (x) { var e = mesh(new THREE.SphereGeometry(0.05, 8, 6), M('#111111', 0.3), 0.85); e.position.set(x * 2.2, 0.85, 0.55); g.add(e); });
        [[-0.15, 0.3], [0.15, 0.3], [0, -0.35]].forEach(function (p) {
          var leg = new THREE.Group(); leg.position.set(p[0], 0.45, p[1]);
          leg.add(mesh(new THREE.CylinderGeometry(0.04, 0.04, 0.4, 6), M('#d9c3a5', 0.6), -0.2));
          var shoe = mesh(new THREE.BoxGeometry(0.12, 0.08, 0.2), M('#ffffff', 0.4), -0.42); shoe.position.z = 0.04; leg.add(shoe);
          var sole = mesh(new THREE.BoxGeometry(0.13, 0.03, 0.21), M('#d62828', 0.5), -0.46); sole.position.z = 0.04; leg.add(sole);
          g.add(leg); legs.push(leg);
        });
        g.userData.legs = legs; return g;
      },
      bombardiro: function () {
        var g = new THREE.Group(), olive = M('#5b6b3a', 0.5), croc = M('#3f8f3a', 0.6), props = [];
        var fus = mesh(new THREE.CylinderGeometry(0.22, 0.15, 1.6, 12), olive); fus.rotation.x = Math.PI / 2; g.add(fus);
        g.add(mesh(new THREE.BoxGeometry(2.2, 0.06, 0.4), olive));
        var fin = mesh(new THREE.BoxGeometry(0.05, 0.35, 0.3), olive, 0.2); fin.position.z = -0.7; g.add(fin);
        var head = mesh(new THREE.BoxGeometry(0.4, 0.33, 0.45), croc); head.position.z = 0.95; g.add(head);
        var snout = mesh(new THREE.BoxGeometry(0.3, 0.14, 0.6), croc, -0.06); snout.position.z = 1.45; g.add(snout);
        for (var i = 0; i < 5; i++) [-1, 1].forEach(function (sx) { var th = mesh(new THREE.ConeGeometry(0.025, 0.06, 4), M('#ffffff', 0.4), -0.15); th.rotation.x = Math.PI; th.position.set(sx * 0.13, -0.15, 1.25 + i * 0.1); g.add(th); });
        [-0.12, 0.12].forEach(function (x) { var e = mesh(new THREE.SphereGeometry(0.06, 8, 6), M('#f4c20d', 0.3), 0.2); e.position.set(x, 0.2, 1.0); g.add(e); });
        [-0.7, 0.7].forEach(function (x) { var pr = mesh(new THREE.BoxGeometry(0.5, 0.04, 0.02), M('#222222', 0.5)); pr.position.set(x, 0, 0.22); g.add(pr); props.push(pr); });
        g.userData.props = props; return g;
      },
      cappuccina: function () {
        var g = new THREE.Group(), skin = M('#f1c9a5', 0.6), pink = M('#f9a8d4', 0.5), cup = M('#ffffff', 0.3);
        g.add(mesh(new THREE.CylinderGeometry(0.035, 0.03, 0.65, 6), skin, 0.33));
        var leg2 = mesh(new THREE.CylinderGeometry(0.035, 0.03, 0.55, 6), skin, 0.62); leg2.rotation.x = Math.PI / 2.4; leg2.position.z = -0.22; g.add(leg2);
        var tutu = mesh(new THREE.ConeGeometry(0.4, 0.22, 16, 1, true), pink, 0.7); g.add(tutu);
        g.add(mesh(new THREE.CylinderGeometry(0.1, 0.13, 0.4, 10), pink, 0.95));
        [-1, 1].forEach(function (sx) { var arm = mesh(new THREE.CylinderGeometry(0.025, 0.025, 0.45, 6), skin, 1.25); arm.position.x = sx * 0.14; arm.rotation.z = sx * -0.35; g.add(arm); });
        g.add(mesh(new THREE.CylinderGeometry(0.2, 0.14, 0.26, 16), cup, 1.33));
        g.add(mesh(new THREE.CylinderGeometry(0.185, 0.185, 0.02, 16), M('#8b5a2b', 0.7), 1.46));
        var handle = mesh(new THREE.TorusGeometry(0.07, 0.02, 6, 12), cup, 1.33); handle.position.x = 0.21; g.add(handle);
        return g;
      }
    };
    var brainWarm = new THREE.Group();                // 每個 GLB 一份不放進場景的分身：只拿來預先編譯 shader
    Object.keys(brainSrc).forEach(function (k) { brainWarm.add(L.clone(brainSrc[k].scene)); });
    var BRAIN_CLIP = { tralalero: 'walk', bombardiro: 'flying' };   // GLB 要播哪個動畫（沒寫就播第一個）
    var BRAIN_YAW = { tung_sahur: 0, tralalero: 0, bombardiro: 0, cappuccina: 0 };   // GLB 面向的修正（弧度）；12/7 實測四個都朝 +z，不用轉
    function brainModel(id, h, byMax) {
      var src = brainSrc[id], g = new THREE.Group(), obj;
      if (src) {
        obj = L.clone(src.scene); g.userData.shared = true;         // 共用 GLB 的幾何和材質：移除時不釋放
        var clips = src.animations || [], want = BRAIN_CLIP[id], clip = clips.filter(function (c) { return want && c.name.split('|').pop().toLowerCase() === want; })[0] || clips[0];
        if (clip) { g.userData.mixer = new THREE.AnimationMixer(obj); g.userData.mixer.clipAction(clip).play(); }
      } else obj = FALLBACK[id]();
      var inner = new THREE.Group(); inner.add(fitObj(obj, h, byMax)); inner.rotation.y = src ? (BRAIN_YAW[id] || 0) : 0;
      g.add(inner); g.userData.parts = src ? {} : obj.userData;
      return g;
    }
    function spawn(id, dur, step, h, byMax) {
      despawn(id);
      var c = live[id] = { id: id, g: brainModel(id, h, byMax), t0: performance.now(), dur: dur, step: step, leave: 0 };
      scene.add(c.g);
      addTween(Math.min(dur, 6) + 0.05, function () {});
      return c;
    }
    function despawn(id) {
      var c = live[id]; if (!c) return;
      scene.remove(c.g); delete live[id];
      if (!c.g.userData.shared) c.g.traverse(function (o) { if (o.geometry) o.geometry.dispose(); if (o.material) (Array.isArray(o.material) ? o.material : [o.material]).forEach(function (m) { m.dispose(); }); });
    }
    function stepChars(now, dt) {
      Object.keys(live).forEach(function (id) {
        var c = live[id], t = (now - c.t0) / 1000;
        if (t >= c.dur) { despawn(id); return; }
        if (c.g.userData.mixer) c.g.userData.mixer.update(dt);
        c.step(t, c, now);
      });
    }
    function robotAxes() {                                      // 笨笨的前方、側邊（世界座標）
      var f = V(-Math.sin(robot.rotation.y), 0, -Math.cos(robot.rotation.y));
      return { f: f, s: V(-f.z, 0, f.x), p: robot.position.clone().setY(0) };
    }
    function across(c, t, from, to, D) {                         // 從 from 跑到 to，面向前進方向
      c.g.position.lerpVectors(from, to, t / D);
      c.g.rotation.y = Math.atan2(to.x - from.x, to.z - from.z);
    }
    var SCENE_CHARS = {
      tralalero: function () {                                  // 鯊魚穿球鞋從笨笨前面跑過去
        var A = robotAxes(), from = A.p.clone().addScaledVector(A.f, 1.4).addScaledVector(A.s, -3.5), to = A.p.clone().addScaledVector(A.f, 1.4).addScaledVector(A.s, 3.5);
        spawn('tralalero', 2.6, function (t, c) {
          across(c, t, from, to, 2.6); c.g.position.y = 0.06 * Math.abs(Math.sin(t * 18));
          (c.g.userData.parts.legs || []).forEach(function (l, i) { l.rotation.x = Math.sin(t * 18 + i * 2.1) * 0.7; });
        }, 1.1);
        return true;
      },
      bombardiro: function () {                                 // 鱷魚轟炸機從天花板下面飛過去
        var A = robotAxes(), y = WALL_H - 1.4, from = A.p.clone().addScaledVector(A.f, 1).addScaledVector(A.s, -7).setY(y), to = A.p.clone().addScaledVector(A.f, 1).addScaledVector(A.s, 7).setY(y);
        spawn('bombardiro', 2.2, function (t, c) {
          across(c, t, from, to, 2.2); c.g.position.y = y + Math.sin(t * 3) * 0.15; c.g.rotation.z = Math.sin(t * 2.5) * 0.15;
          (c.g.userData.parts.props || []).forEach(function (pr) { pr.rotation.z = t * 60; });
        }, 2.6, true);
        return true;
      },
      cappuccina: function () {                                 // 咖啡杯頭芭蕾舞者在笨笨旁邊單腳轉圈
        var A = robotAxes(), at = A.p.clone().addScaledVector(A.f, 0.8).addScaledVector(A.s, 1.3);
        spawn('cappuccina', 4, function (t, c) {
          var k = Math.min(1, t / 0.3, (4 - t) / 0.3);
          c.g.position.copy(at); c.g.position.y = 0.05 * Math.abs(Math.sin(t * Math.PI / BEAT / 2));
          c.g.rotation.y = t * 9; c.g.scale.setScalar(Math.max(0.01, k));
        }, 1.6);
        return true;
      },
      tung_sahur: function () {                                 // 木頭人拿球棒從房間另一頭慢慢走過來，下一句指令才退場
        var room = roomAt[target.x + ',' + target.z], b = roomBox[room] || { x0: 0, y0: 0, x1: house.w - 1, y1: house.h - 1 };
        var A = robotAxes(), far = null, best = -1;
        [[b.x0, b.y0], [b.x1, b.y0], [b.x0, b.y1], [b.x1, b.y1]].forEach(function (cn) { var d = Math.hypot(cn[0] - A.p.x, cn[1] - A.p.z); if (d > best) { best = d; far = V(cn[0], 0, cn[1]); } });
        var dir = far.clone().sub(A.p); if (dir.lengthSq() < 0.01) dir.copy(A.f);
        var stop = A.p.clone().addScaledVector(dir.normalize(), Math.min(1.6, best));
        spawn('tung_sahur', Infinity, function (t, c, now) {
          var k = ease(Math.min(1, t / 5)), sp = 1 + t * 1.5;
          c.g.position.lerpVectors(far, stop, k); c.g.position.y = 0.05 * Math.abs(Math.sin(t * sp * 3)) * (k < 1 ? 1 : 0);
          c.g.rotation.y = Math.atan2(A.p.x - c.g.position.x, A.p.z - c.g.position.z);
          if (c.g.userData.parts.bat) c.g.userData.parts.bat.rotation.x = Math.sin(t * sp * 3) * 0.3;
          if (c.leave) { var lk = (now - c.leave) / 600; c.g.position.y = -lk * 3.2; if (lk >= 1) { despawn('tung_sahur'); idleSince = now; } }
        }, 3.0);
        return true;
      }
    };
    function leaveTung() { var c = live.tung_sahur; if (c && !c.leave) { c.leave = performance.now(); addTween(0.65, function () {}); } }
    function checkTung(now) {
      if (motion.moving() || driving || override) idleSince = now;
      if (live.tung_sahur || !(night || dark) || !lastSt || lastSt.over || !lastSt.robot.tung) return;   // 關卡還沒解鎖／這一句沒骰中
      if (now - idleSince > TUNG_IDLE_MS) playAct('tung_sahur');
    }

    // 後室：燈光變黃、日光燈閃 4 秒，之後恢復原本的燈（顏色存起來還原，亮度由 applyLighting 依白天／夜間重算）
    function startBackrooms() {
      if (BRM) return false;
      BRM = { t0: performance.now(), dur: 4000, hc: hemi.color.clone(), hg: hemi.groundColor.clone(), sc: sun.color.clone(), f: 1 };
      hemi.color.set('#fff3a0'); hemi.groundColor.set('#8f8030'); sun.color.set('#ffe680');
      addTween(4.05, function () {});
      return true;
    }
    function stepBackrooms(now) {
      if (!BRM) return;
      if (now - BRM.t0 >= BRM.dur) { endBackrooms(); return; }
      applyLighting();
      if (Math.random() < 0.25) BRM.f = Math.random() < 0.3 ? 0.15 : 0.75 + Math.random() * 0.4;
      hemi.intensity *= BRM.f * 1.2; sun.intensity *= BRM.f * 0.5; scene.environmentIntensity *= BRM.f;
      lamps.forEach(function (l) { if (l.userData.light) l.userData.light.intensity *= BRM.f; });
    }
    function endBackrooms() { if (!BRM) return; hemi.color.copy(BRM.hc); hemi.groundColor.copy(BRM.hg); sun.color.copy(BRM.sc); BRM = null; applyLighting(); }
    function resetActs() {
      allCats().forEach(endCatAct); Object.keys(live).forEach(despawn); endBackrooms();
      idleSince = performance.now();
    }

    function playAct(id) {
      var ok = CAT_ACTS[id] ? catAct(id) : id === 'backrooms' ? startBackrooms() :
               SCENE_CHARS[id] ? SCENE_CHARS[id]() : false;
      if (!ok) return false;
      sfx('act_' + id);
      actLog.push(id); if (actLog.length > 20) actLog.shift();
      lastActive = performance.now();
      return true;
    }
    function updateActs(R) {
      var acts = R.acts || [], top = acts.length ? acts[acts.length - 1][1] : 0;
      if (R.turn !== actTurn) { if (actTurn !== null) leaveTung(); actTurn = R.turn; idleSince = performance.now(); }
      if (actSeq !== null) acts.forEach(function (a) { if (a[1] > actSeq) playAct(a[0]); });
      actSeq = Math.max(actSeq || 0, top);
    }
    function shakeCam(amp, dur) { if (amp >= shake.amp * Math.max(0, 1 - (performance.now() - shake.t0) / (shake.dur * 1000))) shake = { amp: amp, t0: performance.now(), dur: dur }; }

    function disposeTree(o) {          // 換關：把舊的幾何、材質從 GPU 釋放（貼圖是共用的，不釋放）
      o.traverse(function (m) {
        if (m.userData && m.userData.shared) return;
        if (m.geometry && m.geometry !== crumbGeo && m.geometry !== smudgeGeo && !(m.parent && m.parent.userData.shared)) m.geometry.dispose();
        if (m.material) (Array.isArray(m.material) ? m.material : [m.material]).forEach(function (mt) { mt.dispose(); });
      });
    }
    function buildStatic(st) {
      [staticGroup, decor, ceilGroup].forEach(function (g) { while (g.children.length) { var c0 = g.children[0]; g.remove(c0); disposeTree(c0); } });
      wallGroup.children.slice().forEach(function (c) { if (c !== decor) { wallGroup.remove(c); disposeTree(c); } });
      fogBoxes = {}; wallMeshes = []; furnGroups = []; lamps = []; fans = []; roomBox = {}; roomAt = {};
      house = { w: st.w, h: st.h };
      fine = quality !== 'low';                     // 畫質「低」：不要門框、插座、小物、牆角陰影這些細節
      robotFine.forEach(function (o) { o.visible = fine; });
      var wb = Baker(), fb = fine ? Baker() : null, pb = Baker();   // 牆上的東西（剖面時跟著牆藏起來）、燈具、家具上的小物
      var tile = {}, wall = {};
      st.tiles.forEach(function (t) { tile[t[0] + ',' + t[1]] = t[4]; roomAt[t[0] + ',' + t[1]] = t[4]; });
      st.walls.forEach(function (w) { wall[w[0] + ',' + w[1]] = 1; });
      st.tiles.forEach(function (t) {
        var b = roomBox[t[4]] || (roomBox[t[4]] = { x0: t[0], x1: t[0], y0: t[1], y1: t[1], n: 0 });
        b.x0 = Math.min(b.x0, t[0]); b.x1 = Math.max(b.x1, t[0]); b.y0 = Math.min(b.y0, t[1]); b.y1 = Math.max(b.y1, t[1]); b.n++;
      });
      // 地板：每種材質合併成一個 mesh
      var floors = {};
      st.tiles.forEach(function (t) { var s = FLOOR_STYLE[t[4]] || 'oak'; hquad(floors[s] || (floors[s] = Quads()), t[0], t[1], 0, 1); });
      Object.keys(floors).forEach(function (s) { var m = floors[s].mesh(FLOOR_MATS[s]); m.castShadow = false; staticGroup.add(m); });
      // 牆：牆面就在格子邊界上（撞牆時笨笨真的貼上去）；朝房間的面用該房間的油漆／磁磚，頂面是深色剖面
      var faces = {}, ext = Quads(), top = Quads(), ao = Quads(), wain = Quads(), aoW = Quads(), trims = [];
      function face(room) { return faces[room] || (faces[room] = Quads()); }
      var cols = {}, rows = {};
      st.walls.forEach(function (w) { cols[w[0]] = (cols[w[0]] || 0) + 1; rows[w[1]] = (rows[w[1]] || 0) + 1; });
      st.walls.forEach(function (w) {
        var x = w[0], y = w[1];
        hquad(top, x, y, WALL_H, 1);
        DIRS4.forEach(function (d) {
          var nk = (x + d[0]) + ',' + (y + d[1]);
          if (wall[nk]) return;
          var cx = x + d[0] / 2, cz = y + d[1] / 2, room = tile[nk];
          if (room === undefined) { vquad(ext, cx, cz, d[0], d[1], 0, WALL_H); return; }
          vquad(face(room), cx, cz, d[0], d[1], 0, WALL_H);
          if (room === '書房') vquad(wain, cx + d[0] * 0.012, cz + d[1] * 0.012, d[0], d[1], 0, 0.8 * U);
          // 牆角的陰影（假 AO）：沿著牆在地板上畫一條漸層
          var ax = x + d[0] * 0.5 + d[0] * 0.22, az = y + d[1] * 0.5 + d[1] * 0.22, tx = d[1], tz = -d[0];
          var p0 = [ax - tx / 2 - d[0] * 0.22, 0.004, az - tz / 2 - d[1] * 0.22], p1 = [ax + tx / 2 - d[0] * 0.22, 0.004, az + tz / 2 - d[1] * 0.22];
          var p2 = [ax + tx / 2 + d[0] * 0.22, 0.004, az + tz / 2 + d[1] * 0.22], p3 = [ax - tx / 2 + d[0] * 0.22, 0.004, az - tz / 2 + d[1] * 0.22];
          var up = (p1[0] - p0[0]) * (p3[2] - p0[2]) - (p1[2] - p0[2]) * (p3[0] - p0[0]) < 0;     // 確保朝上
          ao.quad(up ? [p0, p1, p2, p3] : [p1, p0, p3, p2], [0, 1, 0], up ? [[0, 1], [1, 1], [1, 0], [0, 0]] : [[1, 1], [0, 1], [0, 0], [1, 0]]);
          if (fine) {
            // 牆腳往上一小段變暗（踢腳板上方）＋內轉角的直條陰影，讓牆角看起來比較「沉」
            var wx = cx + d[0] * 0.006, wz = cz + d[1] * 0.006;
            aoW.quad([[wx - tx / 2, 0.09, wz - tz / 2], [wx + tx / 2, 0.09, wz + tz / 2], [wx + tx / 2, 0.5, wz + tz / 2], [wx - tx / 2, 0.5, wz - tz / 2]], [d[0], 0, d[1]], [[0, 1], [1, 1], [1, 0], [0, 0]]);
            [[tx, tz], [-tx, -tz]].forEach(function (a) {
              if (!wall[(x + d[0] + a[0]) + ',' + (y + d[1] + a[1])]) return;          // 旁邊那格也是牆＝內轉角
              var ex = wx + a[0] * 0.5, ez = wz + a[1] * 0.5, ix = ex - a[0] * 0.3, iz = ez - a[1] * 0.3;
              aoW.quad([[ex, 0, ez], [ix, 0, iz], [ix, WALL_H, iz], [ex, WALL_H, ez]], [d[0], 0, d[1]], [[0, 1], [0, 0], [1, 0], [1, 1]]);
            });
          }
          // 踢腳板、天花板線板
          var tl = Math.atan2(d[0], d[1]);
          trims.push([cx + d[0] * 0.012, 0.045, cz + d[1] * 0.012, tl, 0], [cx + d[0] * 0.02, WALL_H - 0.04, cz + d[1] * 0.02, tl, 1]);
        });
      });
      Object.keys(faces).forEach(function (room) { var m = faces[room].mesh(paint(room)); wallGroup.add(m); wallMeshes.push(m); });
      // 踢腳板、天花板線板：幾百段同樣的長條 → 用 InstancedMesh 一次畫完
      [baseGeo, crownGeo].forEach(function (geo, kind) {
        var list = trims.filter(function (t) { return t[4] === kind; }), im = new THREE.InstancedMesh(geo, trimMat, list.length || 1), o3 = new THREE.Object3D();
        list.forEach(function (t, i) { o3.position.set(t[0], t[1], t[2]); o3.rotation.set(0, t[3], 0); o3.updateMatrix(); im.setMatrixAt(i, o3.matrix); });
        im.count = list.length; im.instanceMatrix.needsUpdate = true; im.receiveShadow = true; decor.add(im);
      });
      [[ext, extMat], [top, cutMat], [wain, wainMat]].forEach(function (p) { var m = p[0].mesh(p[1]); if (m) { wallGroup.add(m); if (p[1] !== cutMat) wallMeshes.push(m); } });
      var aoM = ao.mesh(aoMat); if (aoM) { aoM.castShadow = aoM.receiveShadow = false; aoM.renderOrder = 1; staticGroup.add(aoM); }
      var aoWM = aoW.mesh(aoWallMat); if (aoWM) { aoWM.castShadow = aoWM.receiveShadow = false; aoWM.renderOrder = 1; decor.add(aoWM); }
      // 哪些牆面前面擺了家具（不掛畫、不裝插座）
      var wins = [];
      var r = rnd(st.w * 131 + st.h * 17 + st.level.length), furnFace = {};
      (st.furniture || []).forEach(function (f) {
        [[f[0], f[1]], [f[0] + (f[4] === 2 ? f[5] : 0), f[1] + (f[4] === 2 ? f[6] : 0)]].forEach(function (c) {
          furnFace[(c[0] + DIRS4[f[3]][0]) + ',' + (c[1] + DIRS4[f[3]][1]) + ',' + ((f[3] + 2) % 4)] = 1;
        });
      });
      // 門口：在牆線上的地板格 → 上面加門楣（看起來像牆上開的門）
      var lint = Quads(), lintFaces = {};
      st.tiles.forEach(function (t) {
        var x = t[0], y = t[1], inCol = cols[x] * 2 >= st.h, inRow = rows[y] * 2 >= st.w;
        if (!inCol && !inRow) return;
        lint.quad([[x - 0.5, DOOR_H, y - 0.5], [x + 0.5, DOOR_H, y - 0.5], [x + 0.5, DOOR_H, y + 0.5], [x - 0.5, DOOR_H, y + 0.5]], [0, -1, 0], [[0, 0], [1, 0], [1, 1], [0, 1]]);
        DIRS4.forEach(function (d) {
          var nk = (x + d[0]) + ',' + (y + d[1]);
          if (wall[nk] || tile[nk] === undefined) return;
          var nIn = inCol ? (cols[x + d[0]] || 0) * 2 >= st.h && d[0] === 0 : (rows[y + d[1]] || 0) * 2 >= st.w && d[1] === 0;
          if (nIn) return;                                   // 同一個門口的另一格
          var f = lintFaces[tile[nk]] || (lintFaces[tile[nk]] = Quads());
          vquad(f, x + d[0] / 2, y + d[1] / 2, d[0], d[1], DOOR_H, WALL_H);
          if (fine) doorTrim(x, y, d, inCol);
        });
      });
      // 門框（門洞外側的線板）＋旁邊的電燈開關、插座
      function doorTrim(x, y, d, inCol) {
        var px = x + d[0] * 0.512, pz = y + d[1] * 0.512, ax = inCol ? 0 : 1, az = inCol ? 1 : 0, sw = false;
        bx(wb, woodTrim, ax ? 1.0 : 0.024, 0.1, az ? 1.0 : 0.024, px, DOOR_H + 0.05, pz);                     // 上框
        [-1, 1].forEach(function (sg) {
          var jx = x + ax * sg, jz = y + az * sg;
          if (!wall[jx + ',' + jz]) return;
          bx(wb, woodTrim, ax ? 0.1 : 0.024, DOOR_H + 0.1, az ? 0.1 : 0.024, px + ax * sg * 0.55, (DOOR_H + 0.1) / 2, pz + az * sg * 0.55);   // 側框
          if (sw || furnFace[jx + ',' + jz + ',' + (d[0] === 1 ? 1 : d[0] === -1 ? 3 : d[1] === 1 ? 2 : 0)]) return;
          sw = true;
          var sx = px + ax * sg * 0.8, sz = pz + az * sg * 0.8, ox = d[0] * 0.012, oz = d[1] * 0.012;
          bx(wb, propMat, ax ? 0.14 : 0.02, 0.22, az ? 0.14 : 0.02, sx, 1.2 * U, sz, '#f4f1ea');                // 開關面板
          bx(wb, propMat, ax ? 0.05 : 0.02, 0.1, az ? 0.05 : 0.02, sx + ox, 1.2 * U, sz + oz, '#d9d2c4');       // 翹翹板開關
          socketAt(px + ax * sg * 1.2, pz + az * sg * 1.2, d);
        });
      }
      var lm = lint.mesh(woodTrim); if (lm) decor.add(lm);
      function socketAt(sx, sz, d) {                                                                           // 插座（離地 30 公分）
        var ax = d[0] ? 0 : 1, az = d[0] ? 1 : 0, ox = d[0] * 0.012, oz = d[1] * 0.012;
        bx(wb, propMat, ax ? 0.16 : 0.02, 0.16, az ? 0.16 : 0.02, sx, 0.3 * U, sz, '#f4f1ea');
        [-1, 1].forEach(function (k) { bx(wb, propMat, ax ? 0.014 : 0.01, 0.04, az ? 0.014 : 0.01, sx + ax * k * 0.03 + ox * 0.8, 0.3 * U, sz + az * k * 0.03 + oz * 0.8, '#2b2b2b'); });
      }
      Object.keys(lintFaces).forEach(function (room) { var m = lintFaces[room].mesh(paint(room)); if (m) decor.add(m); });
      // 窗戶（外牆上，每隔幾格一扇）、掛畫
      st.walls.forEach(function (w) {
        var x = w[0], y = w[1];
        DIRS4.forEach(function (d, i) {
          var nk = (x + d[0]) + ',' + (y + d[1]), room = tile[nk];
          if (room === undefined || wall[nk]) return;
          var outside = !tile[(x - d[0]) + ',' + (y - d[1])] && !wall[(x - d[0]) + ',' + (y - d[1])];
          var along = [[d[1], -d[0]], [-d[1], d[0]]], straight = along.every(function (a) { return wall[(x + a[0]) + ',' + (y + a[1])]; });
          if (!straight || furnFace[x + ',' + y + ',' + i]) return;
          var fx = x + d[0] * 0.5, fz = y + d[1] * 0.5, rot = Math.atan2(d[0], d[1]);
          if (outside && (x * 7 + y * 3) % 5 === 0) { wb.group(windowAt(fx, fz, rot, room === '浴室')); wins.push([fx, fz, d, room === '浴室']); return; }
          if (r() < 0.14) wb.group(artAt(fx, fz, rot, Math.floor(r() * 4), (1.4 + r() * 0.25) * U));
          else if (fine && (x * 5 + y * 11) % 19 === 0) socketAt(fx + d[0] * 0.01, fz + d[1] * 0.01, d);
        });
      });
      // 天花板（從下面看得到、從上面看是透明的）＋吸頂燈＋客廳吊扇
      var ceil = Quads();
      st.tiles.forEach(function (t) { var x = t[0], y = t[1]; ceil.quad([[x - 0.5, WALL_H, y - 0.5], [x + 0.5, WALL_H, y - 0.5], [x + 0.5, WALL_H, y + 0.5], [x - 0.5, WALL_H, y + 0.5]], [0, -1, 0], [[x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1]]); });
      var cm = ceil.mesh(ceilMat); cm.castShadow = false; ceilGroup.add(cm);
      var nLight = 0;
      Object.keys(roomBox).forEach(function (name) {
        var b = roomBox[name], spots = [], nx = Math.max(1, Math.round((b.x1 - b.x0 + 1) / 7)), ny = Math.max(1, Math.round((b.y1 - b.y0 + 1) / 7));
        for (var i = 0; i < nx; i++) for (var j = 0; j < ny; j++) {
          var lx = Math.round(b.x0 + (i + 0.5) * (b.x1 - b.x0 + 1) / nx - 0.5), ly = Math.round(b.y0 + (j + 0.5) * (b.y1 - b.y0 + 1) / ny - 0.5);
          if (tile[lx + ',' + ly] === name) spots.push([lx, ly]);
        }
        spots.forEach(function (s, k) {
          var withFan = name === '客廳' && k === 0;
          var lamp = lampAt(s[0], s[1], withFan, nLight < Q.lights, fb); if (lamp.userData.light) nLight++;
          ceilGroup.add(lamp); lamps.push(lamp);
        });
        // 每個房間中間一張地毯
        var cx = Math.round((b.x0 + b.x1) / 2), cy = Math.round((b.y0 + b.y1) / 2);
        if (tile[cx + ',' + cy] === name && b.n > 12) {
          var rug = furniture(name === '臥室' ? 'rugRound' : 'rugRectangle');
          if (rug) { rug.scale.multiplyScalar(1.6); rug.position.set(cx, 0.003, cy); rug.traverse(function (o) { if (o.isMesh) o.castShadow = false; }); staticGroup.add(rug); if (fine) rugEdge(rug, name === '臥室', pb); }
        }
      });
      // 家具（真的障礙物）
      (st.furniture || []).forEach(function (f) {
        var g = placeFurniture(f); if (!g) return;
        g.traverse(function (o) { if (o.isMesh) o.castShadow = Q.furnShadow; });       // 中／低畫質：家具不投影（地上已經有接地陰影）
        staticGroup.add(g); furnGroups.push(g);
        if (fine) furnProps(g);
      });
      // 細節烘焙成幾個大 mesh：牆上的（跟著牆一起剖面）、天花板燈具、家具上的小物（「高」畫質才投影）
      var shafts = fine ? buildShafts(wins) : [];
      wb.build(decor, false); if (fb) fb.build(ceilGroup, false); pb.build(staticGroup, Q.furnShadow);
      if (st.home) { var dk = dock(); dk.position.set(st.home[0], 0, st.home[1]); staticGroup.add(dk); }
      garden(st, r);
      // 停電：看不到的地方蓋黑色方塊
      st.tiles.forEach(function (t) { fogBox(t[0], t[1], 0.05, staticGroup); });
      st.walls.forEach(function (w) { fogBox(w[0], w[1], WALL_H + 0.05, wallGroup); });
      center.set((st.w - 1) / 2, 0, (st.h - 1) / 2);
      dist = Math.max(st.w, st.h) * 0.72;
      var span = Math.max(st.w, st.h) * 0.75;
      sun.position.set(center.x - 5, 16, center.z + 4); sun.target.position.copy(center);
      Object.assign(sun.shadow.camera, { left: -span, right: span, top: span, bottom: -span, near: 1, far: 50 }); sun.shadow.camera.updateProjectionMatrix();
      // 地板上的「吸過的痕跡」（吸塵模式開著時，笨笨走過的地方會留下比較亮的條紋）
      var tc = document.createElement('canvas'); tc.width = st.w * 16; tc.height = st.h * 16;
      var tt = new THREE.CanvasTexture(tc); tt.colorSpace = THREE.SRGBColorSpace;
      var tm = new THREE.Mesh(new THREE.PlaneGeometry(st.w, st.h), new THREE.MeshBasicMaterial({ map: tt, transparent: true, depthWrite: false }));
      tm.rotation.x = -Math.PI / 2; tm.position.set(st.w / 2 - 0.5, 0.0025, st.h / 2 - 0.5); tm.renderOrder = 2; staticGroup.add(tm);
      trail = { c: tc, g: tc.getContext('2d'), t: tt, last: null, dirty: false, at: 0 };
      collidables = wallMeshes.concat(furnGroups);
      makeMotes(st, shafts);
    }
    var baseGeo = new THREE.BoxGeometry(1, 0.09, 0.024), crownGeo = new THREE.BoxGeometry(1, 0.08, 0.04);
    // ---------- 室內細節（門框、插座、桌上小物、地毯流蘇）：全部丟進 Baker 合併，畫質「低」不做 ----------
    var propMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.62 });         // 小物共用：顏色放在頂點上
    var aoWallMat = new THREE.MeshBasicMaterial({ map: aoTex, transparent: true, depthWrite: false, opacity: 0.55, side: THREE.DoubleSide });
    var PG = { box: new THREE.BoxGeometry(1, 1, 1), cup: new THREE.CylinderGeometry(1, 0.86, 1, 12), cyl: new THREE.CylinderGeometry(1, 1, 1, 12),
               ball: new THREE.IcosahedronGeometry(1, 1), handle: new THREE.TorusGeometry(0.6, 0.18, 6, 10, Math.PI) };
    var o3tmp = new THREE.Object3D();
    function bx(bk, mat, sx, sy, sz, px, py, pz, col) {          // 一個長方塊（世界座標）
      o3tmp.position.set(px, py, pz); o3tmp.rotation.set(0, 0, 0); o3tmp.scale.set(sx, sy, sz); o3tmp.updateMatrix();
      bk.add(mat, PG.box, o3tmp.matrix, col);
    }
    var BOOK_COLS = ['#8c2f39', '#2f5d8c', '#e0c068', '#3c6e47', '#6b4c9a', '#d9d4c5', '#b5651d'];
    // 家具上的小物：在家具自己的座標裡擺（+z＝正面、y＝桌面高度），最後乘上家具的矩陣合併
    function furnProps(g) {
      var t = g.userData.top; if (!t) return;
      var r = rnd(t.seed + 5), h = t.h, W = t.w, Dp = t.d, holder = new THREE.Group(); g.add(holder);
      function piece(geo, col, px, py, pz, sx, sy, sz, ry, rx) {
        var m = new THREE.Mesh(geo, propMat); m.position.set(px, py, pz); m.scale.set(sx, sy, sz); m.rotation.set(rx || 0, ry || 0, 0); m.userData.col = col; holder.add(m); return m;
      }
      function books(x, z, n) { for (var i = 0; i < n; i++) piece(PG.box, BOOK_COLS[Math.floor(r() * 7)], x + (r() - 0.5) * 0.03, h + 0.028 + i * 0.056, z, 0.42 - i * 0.04, 0.054, 0.3 - i * 0.02, (r() - 0.5) * 0.4); }
      function upright(x, z, n) {
        for (var i = 0; i < n; i++) { var bh = 0.32 + r() * 0.12; piece(PG.box, BOOK_COLS[Math.floor(r() * 7)], x + i * 0.065, h + bh / 2, z, 0.058, bh, 0.26); }
        piece(PG.box, BOOK_COLS[Math.floor(r() * 7)], x + n * 0.065 + 0.04, h + 0.15, z, 0.058, 0.32, 0.26, 0, 0).rotation.z = -0.35;
      }
      function mug(x, z) {
        var c = r() < 0.5 ? '#f1ece2' : '#c0392b';
        piece(PG.cup, c, x, h + 0.09, z, 0.07, 0.18, 0.07);
        piece(PG.handle, c, x + 0.065, h + 0.09, z, 0.09, 0.09, 0.09, 0).rotation.z = -Math.PI / 2;
        piece(PG.cyl, '#3b2618', x, h + 0.172, z, 0.06, 0.008, 0.06);
      }
      function plant(x, z, s) {
        s = s || 1;
        piece(PG.cup, '#b5651d', x, h + 0.09 * s, z, 0.1 * s, 0.18 * s, 0.1 * s);
        piece(PG.ball, '#4f7d43', x, h + 0.3 * s, z, 0.16 * s, 0.2 * s, 0.16 * s, r() * 3);
        piece(PG.ball, '#6fa35a', x + 0.06 * s, h + 0.38 * s, z - 0.03 * s, 0.1 * s, 0.13 * s, 0.1 * s, r() * 3);
      }
      function frame(x, z) {
        var fr = piece(PG.box, '#3a2a1e', x, h + 0.17, z, 0.26, 0.34, 0.025, (r() - 0.5) * 0.5, -0.18);
        piece(PG.box, ['#9fc3d8', '#e9c46a', '#e5989b'][Math.floor(r() * 3)], x, h + 0.17, z, 0.2, 0.27, 0.03, fr.rotation.y, -0.18);
      }
      function bottle(x, z, col) { piece(PG.cyl, col, x, h + 0.1, z, 0.045, 0.2, 0.045); piece(PG.cyl, '#f4f4f4', x, h + 0.22, z, 0.02, 0.05, 0.02); }
      var bz = -Dp * 0.18, fz = Dp * 0.15;                    // 靠牆那一側／靠前面一點
      switch (t.key) {
        case 'desk': books(-W * 0.33, bz, 3); mug(W * 0.32, fz); break;
        case 'tv': plant(W * 0.38, 0, 0.9); frame(-W * 0.38, bz); break;
        case 'nightstand': books(W * 0.22, fz, 2); break;
        case 'counter': mug(W * 0.3, fz); bottle(-W * 0.32, bz, '#e0c068'); break;
        case 'counter2': bottle(-W * 0.3, bz, '#3c6e47'); bottle(-W * 0.18, bz, '#c0392b'); break;
        case 'cabinet': plant(-W * 0.25, 0, 0.9); mug(W * 0.25, fz); break;
        case 'bookcase': case 'bookcase2': upright(-W * 0.32, 0, 4); plant(W * 0.28, 0, 0.85); break;
        case 'shelf': case 'wardrobe': piece(PG.box, '#c9b48a', W * 0.15, h + 0.13, 0, 0.5, 0.26, Dp * 0.7, (r() - 0.5) * 0.2); break;   // 收納箱
        case 'basin': bottle(W * 0.3, bz, '#7fb6e8'); break;
        case 'washer': bottle(-W * 0.2, 0, '#2f5d8c'); break;
        case 'bathcab': bottle(-W * 0.3, fz, '#e5989b'); break;
      }
      // 小物合併成一個 mesh，掛在家具自己的 inner 底下：家具擋到鏡頭變透明、地震搖晃時小物會跟著（材質每件家具一份，淡出才不會互相影響）
      g.remove(holder);
      if (!holder.children.length) return;
      var root = new THREE.Group(), bk = Baker(); root.add(holder); bk.group(root);
      bk.build(g.children[0], Q.furnShadow).forEach(function (m) { m.material = propMat.clone(); });
    }
    // 地毯：長方形的兩端加流蘇、圓形的加一圈深色收邊
    function rugEdge(rug, round, bk) {
      rug.updateMatrixWorld(true);
      var box = new THREE.Box3().setFromObject(rug), c = box.getCenter(new THREE.Vector3()), sz = box.getSize(new THREE.Vector3());
      if (round) {
        o3tmp.position.set(c.x, box.max.y - 0.004, c.z); o3tmp.rotation.set(Math.PI / 2, 0, 0); o3tmp.scale.set(1, 1, 1); o3tmp.updateMatrix();
        bk.add(propMat, new THREE.TorusGeometry(Math.min(sz.x, sz.z) / 2 - 0.02, 0.012, 4, 48), o3tmp.matrix, '#7d6b8f', true); return;
      }
      var alongX = sz.x < sz.z, len = alongX ? sz.x : sz.z, half = (alongX ? sz.z : sz.x) / 2, n = Math.floor(len / 0.045);
      [-1, 1].forEach(function (s) {
        for (var i = 0; i < n; i++) {
          var u = -len / 2 + (i + 0.5) * len / n, ex = alongX ? c.x + u : c.x + s * (half + 0.03), ez = alongX ? c.z + s * (half + 0.03) : c.z + u;
          bx(bk, propMat, alongX ? 0.012 : 0.07, 0.004, alongX ? 0.07 : 0.012, ex, 0.006, ez, '#efe6d6');
        }
      });
    }
    // 屋外的小花園（俯瞰時看得到）：樹、灌木、石板路
    var leafMats = ['#5f8f4e', '#6fa35a', '#4f7d43'].map(function (c) { return new THREE.MeshStandardMaterial({ color: c, roughness: 0.9, flatShading: true }); });
    var barkMat = new THREE.MeshStandardMaterial({ color: '#7a5636', roughness: 1 }), stoneMat = new THREE.MeshStandardMaterial({ color: '#cfc6b8', roughness: 0.95 });
    var motes = null;
    // 空氣微粒：整層一個 Points。中／高畫質用柔邊圓點＋疊加發光，窗戶光束裡多撒一些、比較亮；低畫質維持原本的樣子
    function makeMotes(st, shafts) {
      if (motes) { scene.remove(motes.pts); motes.pts.geometry.dispose(); motes.pts.material.dispose(); }
      var n = Math.min(260, st.tiles.length), base = [], cols = [];
      for (var i = 0; i < n; i++) {
        var t = st.tiles[Math.floor(Math.random() * st.tiles.length)];
        base.push([t[0] + rr(0.5), 0.3 + Math.random() * (WALL_H - 0.5), t[1] + rr(0.5), Math.random() * 6]); cols.push(0.45);
      }
      (shafts || []).forEach(function (sh) {                  // 光束裡：沿著光的方向隨機撒
        for (var k = 0; k < 70 && base.length < 900; k++) {
          var u = Math.random(), v = Math.random(), tt = Math.random() * sh.tb, p = sh.at(u, v, tt);
          base.push([p[0], p[1], p[2], Math.random() * 6]); cols.push(1.6);
        }
      });
      var pos = new Float32Array(base.length * 3), g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
      var mat;
      if (fine) {
        var ca = new Float32Array(base.length * 3), c0 = new THREE.Color('#fff1d6');
        cols.forEach(function (k, i) { ca[i * 3] = c0.r * k; ca[i * 3 + 1] = c0.g * k; ca[i * 3 + 2] = c0.b * k; });
        g.setAttribute('color', new THREE.BufferAttribute(ca, 3));
        mat = new THREE.PointsMaterial({ map: softTex, size: 0.075, vertexColors: true, transparent: true, opacity: 0.9, depthWrite: false, blending: THREE.AdditiveBlending });
      } else mat = new THREE.PointsMaterial({ color: '#fff6dc', size: 0.025, transparent: true, opacity: 0.55, depthWrite: false });
      var pts = new THREE.Points(g, mat); pts.frustumCulled = false;
      motes = { pts: pts, base: base, pos: pos, cols: cols, col: g.attributes.color, c0: new THREE.Color('#fff1d6') }; scene.add(pts);
    }
    // 窗戶光束（假的體積光）：從窗框往房間裡斜斜照到地上的四面稜柱（疊加、不寫深度）＋地上一塊光斑。
    // 方向跟著太陽（sun 在房子中心的 (−5, 16, 4) 方向，光往 (+5, −4) 水平走）。整層合併成兩個 mesh。
    var shaftTex = canvasTex(function (g, W, H) {
      var r = rnd(77), ks = [], k0 = 0.7; g.fillStyle = '#000'; g.fillRect(0, 0, W, H);
      for (var i = 0; i < W; i++) { k0 = k0 * 0.6 + (0.3 + 0.7 * r()) * 0.4; ks.push(k0); }          // 一條條的光紋（平滑過的亂數）
      for (var x = 0; x < W; x++) {
        var edge = Math.min(1, Math.min(x, W - 1 - x) / (W * 0.2));
        for (var y = 0; y < H; y++) { var v = y / H, a = ks[x] * edge * (0.28 + 0.72 * Math.pow(v, 1.3)); g.fillStyle = 'rgba(255,255,255,' + a.toFixed(3) + ')'; g.fillRect(x, H - 1 - y, 1, 1); }
      }   // v＝1 在窗邊最亮，往地上慢慢變淡
    }, 64, null, 64);
    shaftTex.wrapS = shaftTex.wrapT = THREE.ClampToEdgeWrapping;
    var patchTex = canvasTex(function (g, S) {
      var gr = g.createRadialGradient(S / 2, S / 2, S * 0.15, S / 2, S / 2, S * 0.5); gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(1, 'rgba(255,255,255,0)');
      g.fillStyle = gr; g.fillRect(0, 0, S, S);
    }, 64);
    var shaftMat = new THREE.MeshBasicMaterial({ map: shaftTex, color: '#ffd9a0', transparent: true, opacity: 0.4, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide, fog: false });
    shaftMat.onBeforeCompile = function (sh) {      // 離相機太近的光束淡掉（相機站在光束裡時不會整個畫面糊白）
      sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying float vCamD;').replace('#include <project_vertex>', '#include <project_vertex>\nvCamD = -mvPosition.z;');
      sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nvarying float vCamD;').replace('#include <opaque_fragment>', 'diffuseColor.a *= smoothstep(0.8, 3.5, vCamD);\n#include <opaque_fragment>');
    };
    var patchMat = new THREE.MeshBasicMaterial({ map: patchTex, color: '#ffd9a0', transparent: true, opacity: 0.38, depthWrite: false, blending: THREE.AdditiveBlending });
    var shaftMeshes = [];
    function buildShafts(wins) {
      var beam = Quads(), patch = Quads(), list = [], LX = 5 / Math.hypot(5, 4), LZ = -4 / Math.hypot(5, 4);
      shaftMeshes = [];
      wins.forEach(function (wv) {
        var fx = wv[0], fz = wv[1], d = wv[2], small = wv[3], w = small ? 0.7 : 0.9, h = (small ? 0.45 : 1.1) * U, y0 = (small ? 1.5 : 0.9) * U;
        var ax = d[1], az = -d[0], into = LX * d[0] + LZ * d[1], side = LX * ax + LZ * az;
        var sh = Math.max(-0.9, Math.min(0.9, side / Math.max(0.35, into))), drop = Math.max(0.75, (y0 + h) / 4.5);
        function at(u, v, t) {                    // u：窗寬方向 0..1、v：高 0..1、t：往房間裡走多遠
          var lx = (u - 0.5) * w + sh * t, ly = y0 + v * h - drop * t, lz = 0.03 + t;
          return [fx + lx * ax + lz * d[0], Math.max(0, ly), fz + lx * az + lz * d[1]];
        }
        var C = [[0, 0], [1, 0], [1, 1], [0, 1]].map(function (c) { return at(c[0], c[1], 0); });
        var E = [[0, 0], [1, 0], [1, 1], [0, 1]].map(function (c) { return at(c[0], c[1], (y0 + c[1] * h) / drop); });
        for (var i = 0; i < 4; i++) { var j = (i + 1) % 4; beam.quad([C[i], C[j], E[j], E[i]], [0, 1, 0], [[0, 1], [1, 1], [1, 0], [0, 0]]); }
        var P = E.map(function (e) { return [e[0], 0.007, e[2]]; });
        var up = (P[1][0] - P[0][0]) * (P[3][2] - P[0][2]) - (P[1][2] - P[0][2]) * (P[3][0] - P[0][0]) < 0;
        patch.quad(up ? P : [P[1], P[0], P[3], P[2]], [0, 1, 0], [[0, 0], [1, 0], [1, 1], [0, 1]]);
        list.push({ at: at, tb: y0 / drop });
      });
      var bm = beam.mesh(shaftMat), pm = patch.mesh(patchMat);
      [[bm, decor], [pm, staticGroup]].forEach(function (q) { if (!q[0]) return; q[0].castShadow = q[0].receiveShadow = false; q[0].renderOrder = 4; q[1].add(q[0]); shaftMeshes.push(q[0]); });
      return list;
    }
    function garden(st, r) {
      var spots = [];
      for (var i = 0; i < 26; i++) {
        var side = i % 4, t = r(), x, z, off = 1.6 + r() * 2.8;
        if (side === 0) { x = -0.5 + t * st.w; z = -0.5 - off; } else if (side === 1) { x = st.w - 0.5 + off; z = -0.5 + t * st.h; }
        else if (side === 2) { x = -0.5 + t * st.w; z = st.h - 0.5 + off; } else { x = -0.5 - off; z = -0.5 + t * st.h; }
        spots.push([x, z]);
      }
      spots.forEach(function (s, i) {
        var g = new THREE.Group(), big = i % 3 === 0;
        if (big) {
          var trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.14, 1.2, 7), barkMat); trunk.position.y = 0.6; g.add(trunk);
          [[0, 1.6, 0.9], [0.3, 2.1, 0.65], [-0.25, 2.3, 0.55]].forEach(function (b, k) {
            var c = new THREE.Mesh(new THREE.IcosahedronGeometry(b[2], 0), leafMats[k % 3]); c.position.set(b[0], b[1], b[0] * 0.5); g.add(c);
          });
        } else {
          var bush = new THREE.Mesh(new THREE.IcosahedronGeometry(0.35 + r() * 0.25, 0), leafMats[i % 3]); bush.position.y = 0.25; bush.scale.y = 0.75; g.add(bush);
        }
        g.traverse(function (o) { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } });
        g.position.set(s[0], 0, s[1]); g.rotation.y = r() * 6; staticGroup.add(g);
      });
      if (st.home) for (var k = 0; k < 6; k++) {                 // 門前的石板路
        var st0 = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.3, 0.04, 8), stoneMat);
        st0.position.set(-1.0 - k * 0.75, 0.0, Math.min(st.h - 1, st.home[1] + 1) + (k % 2) * 0.2); st0.receiveShadow = true; staticGroup.add(st0);
      }
    }
    function fogBox(x, y, h, parent) {
      var f = new THREE.Mesh(new THREE.BoxGeometry(1.001, h, 1.001), fogMat); f.position.set(x, h / 2 - 0.01, y); f.visible = false;
      parent.add(f); fogBoxes[x + ',' + y] = f;
    }
    // 窗簾的皺褶：一片有波浪的平面（共用幾何，用 scale 拉到需要的高度）
    var curtainGeo = (function () {
      var g = new THREE.PlaneGeometry(0.26, 1, 14, 1), p = g.attributes.position;
      for (var i = 0; i < p.count; i++) { var u = p.getX(i) / 0.26 + 0.5; p.setZ(i, Math.sin(u * Math.PI * 6) * 0.018 + 0.018); }
      g.computeVertexNormals(); return g;
    })();
    var darkTrim = new THREE.MeshStandardMaterial({ color: '#3a3330', roughness: 0.7 }), metalMat = new THREE.MeshStandardMaterial({ color: '#b9bcc0', roughness: 0.3, metalness: 0.8 });
    function windowAt(x, z, rot, small) {
      var g = new THREE.Group(), w = small ? 0.7 : 0.9, h = (small ? 0.45 : 1.1) * U, y0 = (small ? 1.5 : 0.9) * U;
      function box(sx, sy, sz, px, py, pz, mat) { var m = new THREE.Mesh(new THREE.BoxGeometry(sx, sy, sz), mat || trimMat); m.position.set(px, py, pz); g.add(m); return m; }
      var glass = new THREE.Mesh(new THREE.PlaneGeometry(w, h), glassMat); glass.position.set(0, y0 + h / 2, 0.006); g.add(glass);
      [[w + 0.08, 0.05, 0, y0 - 0.0], [w + 0.08, 0.05, 0, y0 + h], [0.05, h, -w / 2 - 0.0, y0 + h / 2], [0.05, h, w / 2, y0 + h / 2], [0.03, h, 0, y0 + h / 2]].forEach(function (b) {
        box(b[0], b[1], 0.04, b[2], b[3], 0.02);
      });
      box(w + 0.16, 0.03, 0.1, 0, y0 - 0.03, 0.05);                                         // 窗台
      if (fine) {
        box(w, 0.025, 0.035, 0, y0 + h * (small ? 0.5 : 0.62), 0.018);                       // 橫向窗格（氣窗）
        box(w + 0.12, 0.05, 0.02, 0, y0 - 0.075, 0.01);                                       // 窗台下的飾板
        box(w + 0.16, 0.03, 0.03, 0, y0 + h + 0.04, 0.03);                                    // 上框的線板
        box(0.02, 0.012, 0.012, w * 0.25, y0 + h * 0.5, 0.045, metalMat);                    // 窗戶把手
        box(0.02, 0.012, 0.012, -w * 0.25, y0 + h * 0.5, 0.045, metalMat);
      }
      if (!small) {
        [-1, 1].forEach(function (s) {
          var ch = h + 0.3 * U;
          if (fine) { var c = new THREE.Mesh(curtainGeo, curtainMat); c.scale.y = ch; c.position.set(s * (w / 2 + 0.13), y0 + h / 2 - 0.05, 0.04); g.add(c); }
          else { var c2 = new THREE.Mesh(new THREE.PlaneGeometry(0.2, ch), curtainMat); c2.position.set(s * (w / 2 + 0.12), y0 + h / 2 - 0.05, 0.05); g.add(c2); }
        });
        if (fine) {                                                                           // 窗簾桿＋兩端的圓頭
          var rod = new THREE.Mesh(new THREE.CylinderGeometry(0.012, 0.012, w + 0.62, 8), darkTrim); rod.rotation.z = Math.PI / 2; rod.position.set(0, y0 + h + 0.3 * U / 2 + 0.02, 0.07); g.add(rod);
          [-1, 1].forEach(function (s) { var k = new THREE.Mesh(new THREE.SphereGeometry(0.025, 8, 6), darkTrim); k.position.set(s * (w / 2 + 0.31), rod.position.y, 0.07); g.add(k); });
        }
      }
      g.position.set(x, 0, z); g.rotation.y = rot; return g;
    }
    function artAt(x, z, rot, k, y) {
      var g = new THREE.Group(), w = 0.6 + (k % 2) * 0.2, h = 0.8;
      var fr = new THREE.Mesh(new THREE.BoxGeometry(w + 0.05, h + 0.05, 0.03), woodTrim); fr.position.set(0, y, 0.015); g.add(fr);
      var pic = new THREE.Mesh(new THREE.PlaneGeometry(w, h), ARTS[k]); pic.position.set(0, y, 0.032); g.add(pic);
      g.position.set(x, 0, z); g.rotation.y = rot; return g;
    }
    var lampOn = new THREE.MeshBasicMaterial({ color: '#fff4dc', toneMapped: false }), lampOff = new THREE.MeshStandardMaterial({ color: '#d9d4c8' });
    // 吸頂燈的外殼（淺淺的燈罩），畫質「低」以外才有
    var lampShadeGeo = new THREE.LatheGeometry([new THREE.Vector2(0.27, -0.075), new THREE.Vector2(0.325, -0.07), new THREE.Vector2(0.35, -0.04), new THREE.Vector2(0.355, 0), new THREE.Vector2(0.37, 0.008)], 32);
    function lampAt(x, z, fan, withLight, fb) {
      var g = new THREE.Group();
      var disc = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.32, 0.06, 32), lampOn); disc.position.y = WALL_H - 0.04; g.add(disc);
      var rim = new THREE.Mesh(new THREE.TorusGeometry(0.31, 0.015, 8, 32), trimMat); rim.rotation.x = Math.PI / 2; rim.position.y = WALL_H - 0.07;
      g.userData.disc = disc;
      var o3 = new THREE.Object3D(); o3.position.set(x, 0, z);
      if (fb) {                                                                                // 燈罩、邊框合併到整層一個 mesh
        rim.position.x = x; rim.position.z = z; rim.updateMatrix(); fb.add(trimMat, rim.geometry, rim.matrix, null, true);
        o3.position.y = WALL_H - 0.004; o3.updateMatrix(); fb.add(trimMat, lampShadeGeo, o3.matrix);
      } else g.add(rim);
      if (fan) {
        var f = new THREE.Group(); f.position.y = WALL_H - 0.32;
        var rod = new THREE.Mesh(new THREE.CylinderGeometry(0.02, 0.02, 0.25, 8), woodTrim); rod.position.y = 0.15; f.add(rod);
        f.add(new THREE.Mesh(new THREE.CylinderGeometry(0.09, 0.11, 0.08, 20), woodTrim));
        for (var i = 0; i < 4; i++) { var bl = new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.012, 0.14), wainMat); bl.position.x = 0.38; var arm = new THREE.Group(); arm.rotation.y = i * Math.PI / 2; arm.add(bl); f.add(arm); }
        g.add(f); fans.push(f); disc.position.y = WALL_H - 0.04;
      }
      if (withLight) {
        var L1 = new THREE.PointLight(0xffe2b8, 12, 20, 1.6); L1.position.y = WALL_H - 0.35; g.add(L1); g.userData.light = L1;
      }
      g.position.set(x, 0, z); return g;
    }

    // ---------- 動態物件（有變才重建）----------
    function makeObj(e, x, y) {
      if (e === '🧱') return lego(x * 7 + y * 3);
      if (e === '🧦') return sock();
      if (e === '➰') return cable(x * 5 + y);
      if (e === '💩') return poop();
      if (e === '💧') return puddle();
      if (e === '🕳️') return hole(x * 13 + y);
      if (e === '🍌') return banana();
      if (e === '🧰') return toolbox();
      return null;
    }
    function syncDyn(want) {
      Object.keys(dynObjs).forEach(function (k) { if (!want[k]) { dynGroup.remove(dynObjs[k]); delete dynObjs[k]; } });
      Object.keys(want).forEach(function (k) {
        if (dynObjs[k]) return;
        var w = want[k], g = w.dirt ? dirt(w.x * 31 + w.y * 7) : makeObj(w.e, w.x, w.y);
        if (!g) return; g.position.set(w.x, 0, w.y); dynGroup.add(g); dynObjs[k] = g;
      });
    }
    function syncPets(kind, spots) {
      var list = pets[kind];
      while (list.length < spots.length) {
        var p = kind === 'roach' ? { g: roach(), roach: true } : makePet(kind); if (!p) return;
        list.push(p); scene.add(p.g);
        var s0 = spots[list.length - 1];
        if (kind === 'cat' && rideOff) { p.g.position.copy(robot.position); p.hop = 1; rideOff = false; } else p.g.position.set(s0[0], 0, s0[1]);
      }
      while (list.length > spots.length) { var old = list.pop(); scene.remove(old.g); }
      list.forEach(function (p, i) { p.target = new THREE.Vector3(spots[i][0], 0, spots[i][1]); });
    }
    var rideOff = false;

    function newGame() {      // 換關或重來：把笨笨組回去、清掉特效和痕跡
      resetActs();
      PARTS.forEach(function (p) {
        if (p.parent !== body) body.add(p);
        p.position.copy(p.userData.home.pos); p.quaternion.copy(p.userData.home.quat);
      });
      debris.forEach(function (d) { if (d.extra) scene.remove(d.o); }); debris = [];
      while (fxGroup.children.length) fxGroup.remove(fxGroup.children[0]);
      parts.forEach(function (s) { scene.remove(s); s.material.dispose(); }); parts = [];
      shellMat.color.set('#24282f'); shellMat.emissive.set('#000000');
      wrecked = false; override = null; bump.off.set(0, 0, 0); bump.pending = null; robot.visible = true; body.position.set(0, 0, 0); body.rotation.set(0, 0, 0);
      if (trail) { trail.g.clearRect(0, 0, trail.c.width, trail.c.height); trail.t.needsUpdate = true; trail.last = null; }
      if (riderCat) { robot.remove(riderCat.g); riderCat = null; }
      if (recDone) recDone.style.display = 'none';
    }

    function update(st) {
      lastSt = st; lastActive = performance.now();
      var key = [st.level, st.w, st.h, st.walls.length, st.tiles.length, (st.furniture || []).length].join('|');
      var rebuilt = key !== staticKey;
      if (rebuilt) {
        staticKey = key; buildStatic(st); levelAt = performance.now(); autoHold = levelAt + 3000;
        ['cat', 'dog', 'roach'].forEach(function (k) { pets[k].forEach(function (p) { scene.remove(p.g); }); pets[k] = []; });
        Object.keys(dynObjs).forEach(function (k) { dynGroup.remove(dynObjs[k]); }); dynObjs = {}; prevDirt = {}; first = true; forbKey = '';
      }
      if (st.gid !== gid) { gid = st.gid; newGame(); first = true; levelAt = performance.now(); }
      dark = !!st.dark;
      var vis = {};
      st.tiles.forEach(function (t) { vis[t[0] + ',' + t[1]] = t[3]; });
      st.walls.forEach(function (w) { vis[w[0] + ',' + w[1]] = w[2]; });
      Object.keys(fogBoxes).forEach(function (k) { fogBoxes[k].visible = dark && !vis[k]; });
      // 灰塵、物件
      var want = {}, nowDirt = {}, cats = [], dogs = [], roaches = [];
      st.dirt.forEach(function (d) { want['d' + d[0] + ',' + d[1]] = { dirt: 1, x: d[0], y: d[1] }; nowDirt[d[0] + ',' + d[1]] = 1; });
      if (!first) Object.keys(prevDirt).forEach(function (k) { if (!nowDirt[k]) { var p = k.split(','); burst(+p[0], +p[1]); } });
      prevDirt = nowDirt;
      st.objects.forEach(function (o) {
        var e = o[2];
        if (e === '🐱') cats.push([o[0], o[1]]); else if (e === '🐶') dogs.push([o[0], o[1]]); else if (e === '🪳') roaches.push([o[0], o[1]]);
        else want[e + o[0] + ',' + o[1]] = { e: e, x: o[0], y: o[1] };
      });
      syncDyn(want);
      // 禁區：半透明紅色地板＋標示（禁區清單變了才重畫）
      var fk = st.rooms.filter(function (r) { return r[3]; }).map(function (r) { return r[0]; }).join(',') + (dark ? 'd' : '');
      if (fk !== forbKey) {
        forbKey = fk;
        while (roomGroup.children.length) roomGroup.remove(roomGroup.children[0]);
        var forb = {}, Q = Quads();
        st.rooms.forEach(function (rm) { if (rm[3]) forb[rm[0]] = rm; });
        st.tiles.forEach(function (t) { if (forb[t[4]] && !dark) hquad(Q, t[0], t[1], 0.008, 0.98); });
        var fm = Q.mesh(new THREE.MeshBasicMaterial({ color: '#ef4444', transparent: true, opacity: 0.22, depthWrite: false }));
        if (fm) { fm.castShadow = fm.receiveShadow = false; roomGroup.add(fm); }
        Object.keys(forb).forEach(function (n) { var rm = forb[n], s = sprite('🚫', 0.5); s.position.set(rm[1] - 0.5, 1.6, rm[2] - 0.5); roomGroup.add(s); });
      }
      // 笨笨
      var R = st.robot, moved = R.x !== target.x || R.y !== target.z || R.facing !== target.f;
      if (moved && !first && bump.to.lengthSq() > 0) { bump.from.copy(bump.off); bump.to.set(0, 0, 0); bump.t0 = performance.now(); bump.dur = 260; }
      target.x = R.x; target.z = R.y; target.f = R.facing;
      lidMat.color.set(R.lid); thinking = !!R.thinking;
      driving = !!R.driving; vac = !!R.vac; dmg = R.dmg || 0;
      ringMat.color.set(R.low ? '#ef4444' : '#38bdf8'); ringMat.emissive.set(R.low ? '#ef4444' : '#38bdf8');
      setMeme(R.meme);                     // 頭上的迷因圖（null＝不顯示；只有 id 變了才換貼圖）
      drawFace(wrecked || st.over === 'exploded' ? 'dead' : dmg ? 'hurt' : R.thinking ? 'think' : R.rider ? 'love' :
               ({ '😄': 'happy', '😠': 'angry', '🥺': 'sad', '😎': 'cool', '😱': 'scared' }[R.emotion] || 'n'));
      applyLighting();
      // 搭便車的貓
      if (R.rider && !riderCat) {
        riderCat = makePet('cat');
        if (riderCat) { riderCat.g.position.set(0, 0.16, 0.02); riderCat.g.scale.setScalar(0.8); robot.add(riderCat.g); riderCat.hop = 1; }
      } else if (!R.rider && riderCat) { robot.remove(riderCat.g); riderCat = null; rideOff = true; }
      syncPets('cat', cats); syncPets('dog', dogs); syncPets('roach', roaches);
      rideOff = false;
      if (moved) idleSince = performance.now();
      updateActs(R);                       // 迷因演出（只演新的 seq）
      // 特效（只播新的）
      var fx = st.fx || [], maxId = fx.length ? fx[fx.length - 1][0] : 0;
      if (first || maxId < lastFx) lastFx = maxId;
      fx.forEach(function (f) { if (f[0] > lastFx) playFx(f); });
      lastFx = Math.max(lastFx, maxId);
      if (!override) motion.push(R.x, R.y, R.facing * Math.PI / 2, (st.tick || 0.5) * 1000, Date.now());
      var ov = st.over === 'clear' ? '🎉 CLEAR!' : (st.over ? (FAIL_TXT[st.over] || '💀 失敗') : '');
      if (ov !== overState) {
        overState = ov;
        if (ov) later(st.over === 'exploded' ? 1.2 : 0.3, function () { if (overState === ov) { over.textContent = ov; over.style.display = 'block'; } });
        else over.style.display = 'none';
        over.style.color = st.over === 'clear' ? '#2a9d8f' : '#d62828';
      }
      if (first) { motion.jump(R.x, R.y, R.facing * Math.PI / 2); robot.position.set(R.x, 0, R.y); robot.rotation.y = -R.facing * Math.PI / 2; first = false; }
      if (rebuilt) renderer.compile(scene, camera);   // 新場景的 shader 先編譯好，第一次出現時才不會卡一下
      if (rebuilt && brainWarm.children.length) renderer.compile(brainWarm, camera, scene);   // brainrot GLB 也先編譯（用這一關的燈光）
    }
    // 燈光：暗的關卡（遊戲規則）或 🌙 夜間（純畫面效果，不影響遊戲）都用同一組暗燈
    function applyLighting() {
      var dk = dark || night;
      hemi.intensity = dk ? 0.06 : 0.55; sun.intensity = dk ? 0.08 : 1.3; headlight.intensity = dark ? 8 : night ? 3.5 : 0;
      scene.environmentIntensity = dk ? 0.12 : 0.9;
      scene.environment = dk ? null : envTex; glassMat.color.set(dk ? '#1b2235' : '#ffffff');   // 窗外也變成夜空          // three r160 還沒有 environmentIntensity：晚上／停電直接拿掉環境光，不然地板還是亮的
      ceilMat.emissiveIntensity = dk ? 0.02 : 0.32;
      // 停電：燈全關；夜間模式：吸頂燈開著但調暗（暖色），畫面主要靠燈和笨笨的 LED 照亮
      lamps.forEach(function (l) { if (l.userData.light) l.userData.light.intensity = dark ? 0 : night ? 2.2 : 7; l.userData.disc.material = dark ? lampOff : lampOn; });
    }
    function setNight(on) {
      if (on && dark) { toast('🌙 這一關本來就是暗的，夜間模式不用再開。', 4000); return night; }   // 只擋「打開」；關掉永遠可以
      night = !!on;
      root.classList.toggle('bd-night', night);
      applyLighting(); lastActive = performance.now();
      return night;
    }

    // ---------- 特效 ----------
    function fwdOf(f) { return V(DIRS4[f][0], 0, DIRS4[f][1]); }
    function playFx(f) {
      var kind = f[1], x = f[2], y = f[3], dir = f[4], extra = f[5] || {};
      if (kind === 'bump') bump.pending = { x: x, y: y, f: dir };
      else if (kind === 'smoke') later(bump.pending ? 0.25 : 0, function () {   // 受損升一級（1 冒煙 … 5 過熱警報）
        var lv = extra.stage || 1, p = robot.position.clone().add(V(0, 0.25, 0));
        for (var i = 0; i < 6 + lv * 3; i++) smokePuff(p, lv >= 3, lv >= 3);
        sparks(p, 8 + lv * 6, lv >= 4 ? '#ff9a3c' : '#ffd27a', 1.4 + lv * 0.2);
        flash(p, lv >= 5 ? 0xff2a2a : lv >= 4 ? 0xff7a1a : 0xffaa55, 4 + lv * 3, 0.3);
        sfx(['smoke', 'smoke', 'zap', 'sputter', 'ignite', 'alarm'][lv] || 'smoke');
        if (lv >= 2) shakeCam(0.03 + lv * 0.015, 0.4);
      });
      else if (kind === 'boom') {
        var delay = override ? 1.0 : bump.pending ? 0.3 : 0;
        later(delay, function () { explode(override ? V(x, -0.2, y) : robot.position.clone()); });
      }
      else if (kind === 'fall') fall(x, y);
      else if (kind === 'rescue') { if (override) override.rescue = { x: x, y: y, f: dir }; }
      else if (kind === 'spin') { spin = { t0: performance.now(), dur: 900, amt: Math.PI * 4 }; sfx('spin'); }
      else if (kind === 'quake') { shakeCam(0.16, 1.8); quakeT = performance.now(); sfx('quake'); }
      else if (kind === 'repair') {
        sfx('repair');
        for (var i = 0; i < 24; i++) {
          var a = i / 24 * 6.28;
          emit({ pos: V(x + Math.cos(a) * 0.4, 0.05, y + Math.sin(a) * 0.4), vel: V(-Math.cos(a) * 0.2, 0.9, -Math.sin(a) * 0.2), color: '#7CFC9A', size0: 0.07, size1: 0.02, life: 1, alpha: 1, add: true });
        }
      }
      else if (kind === 'gulp') { sparks(V(x, 0.1, y), 16, '#fff2a8', 0.8); sfx('gulp'); }
      else if (kind === 'ride_on') { sfx('meow'); }
      else if (kind === 'coin') {
        sfx('coin');
        var coin = new THREE.Mesh(new THREE.CylinderGeometry(0.09, 0.09, 0.02, 24), new THREE.MeshStandardMaterial({ color: '#f5c542', metalness: 0.9, roughness: 0.25, emissive: '#5a4100' }));
        coin.rotation.x = Math.PI / 2; fxGroup.add(coin);
        addTween(1.1, function (k) { coin.position.set(x, 0.2 + Math.sin(Math.min(1, k * 1.6) * Math.PI / 2) * 0.7, y); coin.rotation.z = k * 18; coin.material.opacity = 1; coin.scale.setScalar(k > 0.8 ? (1 - k) * 5 : 1); },
                 function () { fxGroup.remove(coin); sparks(V(x, 0.9, y), 10, '#ffe17a', 0.6); });
      }
      else if (kind === 'clear') {
        sfx('clear'); spin = { t0: performance.now(), dur: 1400, amt: Math.PI * 4 };
        var cols = ['#e63946', '#f4a261', '#e9c46a', '#2a9d8f', '#457b9d', '#b5179e'];
        for (var c = 0; c < 90; c++) {
          var pc = new THREE.Mesh(confettiGeo, new THREE.MeshBasicMaterial({ color: cols[c % 6], side: THREE.DoubleSide }));
          pc.position.set(x + rr(0.3), 0.3, y + rr(0.3)); fxGroup.add(pc);
          debris.push({ o: pc, extra: true, v: V(rr(2.2), 3 + Math.random() * 2.5, rr(2.2)), w: V(rr(14), rr(14), rr(14)), r: 0.005, slow: true });
        }
      }
      else if (kind === 'ride_off') { sfx('meow'); }
    }
    var confettiGeo = new THREE.PlaneGeometry(0.06, 0.035);
    function flash(p, col, power, dur) {
      var l = new THREE.PointLight(col, 0, 6, 1.5); l.position.copy(p); fxGroup.add(l);
      addTween(dur, function (k) { l.intensity = power * (k < 0.15 ? k / 0.15 : 1 - (k - 0.15) / 0.85); }, function () { fxGroup.remove(l); });
    }
    function startBump(b) {
      // 從格子中心往前打一條射線，找到真的會碰到的東西（牆面、家具正面、寵物）→ 笨笨開過去貼上它
      var o = V(b.x, 0.09, b.y), d = fwdOf(b.f), hit = null;
      raycaster.set(o, d); raycaster.far = 2.2;
      var hits = raycaster.intersectObjects(collidables.concat(pets.cat.concat(pets.dog).map(function (p) { return p.g; })), true);
      if (hits.length) hit = hits[0].distance;
      var reach = hit === null ? 0.5 - R_BOT : Math.max(0, Math.min(hit - R_BOT - 0.004, 1.5));
      bump.from.copy(bump.off); bump.to.copy(d).multiplyScalar(reach); bump.t0 = performance.now();
      bump.dur = Math.max(90, reach / 2.4 * 1000); bump.at = { p: o.clone().addScaledVector(d, reach + R_BOT), d: d };
      later(bump.dur / 1000, function () {
        bump.squash = 1; shakeCam(0.07, 0.35); sfx('bump');
        var p = bump.at.p.clone(); p.y = 0.1; dust(p, 10); sparks(p, 5, '#ffe9b0', 0.6);
        bump.to.addScaledVector(bump.at.d, -0.02);            // 撞到後微微彈回
        bump.from.copy(bump.off); bump.t0 = performance.now(); bump.dur = 140;
      });
    }
    function burst(x, z) {
      sfx('clean');
      for (var i = 0; i < 18; i++) emit({ pos: V(x, 0.08, z), vel: V(rr(0.5), 0.6 + Math.random() * 0.6, rr(0.5)), color: '#fff3b0', size0: 0.06, size1: 0.01, life: 0.8, alpha: 1, add: true, grav: 1.5 });
      if (trail) { var g = trail.g; g.fillStyle = 'rgba(255,255,255,0.18)'; g.beginPath(); g.arc((x + 0.5) * 16, (z + 0.5) * 16, 7, 0, 7); g.fill(); trail.dirty = true; }
    }
    function explode(p) {
      if (wrecked) return;
      wrecked = true; sfx('boom'); shakeCam(0.32, 1.3); flash(p.clone().add(V(0, 0.5, 0)), 0xffa040, 60, 0.7);
      drawFace('dead');
      // 火球
      [['#fff1b8', 0.9, 0.35], ['#ffb347', 1.4, 0.55], ['#ff5a1f', 1.8, 0.75]].forEach(function (c, i) {
        var m = new THREE.Mesh(new THREE.SphereGeometry(0.5, 20, 14), new THREE.MeshBasicMaterial({ color: c[0], transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false }));
        m.position.copy(p).add(V(0, 0.3, 0)); fxGroup.add(m);
        addTween(c[2], function (k) { m.scale.setScalar(0.2 + c[1] * Math.sqrt(k)); m.material.opacity = 1 - k; m.position.y = p.y + 0.3 + k * 0.4; }, function () { fxGroup.remove(m); });
      });
      // 衝擊波
      var ringM = new THREE.Mesh(new THREE.RingGeometry(0.85, 1, 48), new THREE.MeshBasicMaterial({ color: '#ffd8a8', transparent: true, depthWrite: false, side: THREE.DoubleSide, toneMapped: false }));
      ringM.rotation.x = -Math.PI / 2; ringM.position.set(p.x, 0.02, p.z); fxGroup.add(ringM);
      addTween(0.6, function (k) { ringM.scale.setScalar(0.2 + k * 3); ringM.material.opacity = 0.8 * (1 - k); }, function () { fxGroup.remove(ringM); });
      // 焦黑的痕跡
      var sc = new THREE.Mesh(new THREE.PlaneGeometry(2.0, 2.0), new THREE.MeshBasicMaterial({ map: contactTex, transparent: true, depthWrite: false, color: '#000', opacity: 0.95 }));
      sc.rotation.x = -Math.PI / 2; sc.position.set(p.x, 0.006, p.z); fxGroup.add(sc);
      // 零件飛出去
      robot.updateMatrixWorld(true);
      PARTS.forEach(function (o, i) {
        if (o === shell) return;
        scene.attach(o);
        var a = Math.random() * 6.28;
        debris.push({ o: o, v: V(Math.cos(a) * (1 + Math.random() * 2), 3 + Math.random() * 3, Math.sin(a) * (1 + Math.random() * 2)), w: V(rr(9), rr(9), rr(9)), r: 0.06 });
      });
      for (var i = 0; i < 16; i++) {
        var ch = mesh(new THREE.BoxGeometry(0.04 + Math.random() * 0.06, 0.02 + Math.random() * 0.03, 0.04 + Math.random() * 0.05), M(i % 3 ? '#2a2d33' : '#98c1d9', 0.6));
        ch.position.copy(p).add(V(0, 0.15, 0)); scene.add(ch); var a2 = Math.random() * 6.28;
        debris.push({ o: ch, extra: true, v: V(Math.cos(a2) * (1.5 + Math.random() * 3), 2 + Math.random() * 4, Math.sin(a2) * (1.5 + Math.random() * 3)), w: V(rr(12), rr(12), rr(12)), r: 0.02 });
      }
      shellMat.color.set('#121212'); shellMat.emissive.set('#5a1a00');
      addTween(3, function (k) { shellMat.emissive.setRGB(0.35 * (1 - k), 0.1 * (1 - k), 0); });
      for (var j = 0; j < 26; j++) smokePuff(p.clone().add(V(0, 0.3, 0)), true, true);
      sparks(p.clone().add(V(0, 0.3, 0)), 50, '#ffcf70', 2.6);
      if (riderCat) { robot.remove(riderCat.g); riderCat = null; }
    }
    function fall(x, y) {
      sfx('fall');
      var start = robot.position.clone(), hole = V(x, 0, y), t0 = performance.now();
      override = { t0: t0, rescue: null, fn: function (now) {
        var t = (now - t0) / 1000;
        if (t < 0.3) { robot.position.lerpVectors(start, hole, t / 0.3); return false; }
        if (t < 1.1) {
          var k = (t - 0.3) / 0.8; robot.position.copy(hole); robot.position.y = -1.4 * k * k;
          body.rotation.x = -k * 1.1; body.rotation.z = Math.sin(k * 9) * 0.2;
          if (Math.random() < 0.3) dust(V(x, 0.05, y), 2);
          return false;
        }
        robot.visible = false; body.rotation.set(0, 0, 0);
        if (wrecked) { override.hide = true; return t > 1.3; }
        var rs = override.rescue; if (!rs) return t > 1.6;
        if (t < 1.5) return false;
        var k2 = Math.min(1, (t - 1.5) / 0.5);
        robot.visible = true; robot.position.set(rs.x, 1.6 * (1 - k2) * (1 - k2) + Math.abs(Math.sin(k2 * 6)) * 0.08 * (1 - k2), rs.y);
        robot.rotation.y = -rs.f * Math.PI / 2;
        if (k2 >= 1) { sfx('rescue'); dust(V(rs.x, 0.05, rs.y), 8); return true; }
        return false;
      } };
    }

    // 相機操作
    host.addEventListener('click', function (e) {
      if (!e.target.closest('[data-camnext]')) return;
      var i = 0; CAMS.forEach(function (c, k) { if (c[0] === cam) i = k; });
      setCam(CAMS[(i + 1) % CAMS.length][0]);
    });
    function setCam(c, auto) {
      if (c === 'cctv' && cam !== 'cctv') cctvPick++;         // 每次切到監視器，換房間的下一個角落
      if (REC && !auto) REC.lastCut = performance.now();      // 錄影時手動換機位：導播重新計時
      cam = c; lastActive = performance.now();
      var btn = bar.querySelector('[data-camnext]');
      CAMS.forEach(function (k) { if (k[0] === c) btn.textContent = k[1] + ' ▸'; });
      host.classList.toggle('bd-cctv', c === 'cctv');
      hint.textContent = { follow: '🎥 跟隨：相機在笨笨背後，畫面的左右＝笨笨的左右', eye: '👀 笨笨視角：笨笨的眼睛看出去', top: '🗺️ 俯瞰：在畫面上拖曳轉視角、滾輪縮放（牆會自動降低）', cctv: '📹 監視器：房間角落的監視器' }[c];
    }
    setCam('follow');
    var drag = null, cvs = renderer.domElement;
    cvs.addEventListener('pointerdown', function (e) { drag = e.clientX; });
    cvs.addEventListener('pointermove', function (e) {
      if (cam !== 'top' || drag === null || Math.abs(e.clientX - drag) < 3) return;   // 只有俯瞰時才能拖曳；點畫面不會換視角
      yaw -= (e.clientX - drag) * 0.01; drag = e.clientX; lastActive = performance.now();
    });
    cvs.addEventListener('pointerup', function () { drag = null; });
    cvs.addEventListener('pointerleave', function () { drag = null; });
    cvs.addEventListener('wheel', function (e) { if (cam !== 'top') return; e.preventDefault(); dist = Math.max(4, Math.min(40, dist * (1 + e.deltaY * 0.001))); lastActive = performance.now(); }, { passive: false });

    // ---------- 後製（中／高畫質）：泛光（只讓燈、LED、燈條、火光這些超過 1 的亮點發光）、暗角＋底片顆粒。GTAO 試過：物件邊緣會出現雜訊鋸齒，拍影片不能用，所以拿掉 ----------
    // 外掛模組跟 three.js 本體一樣從 CDN 載入，而且要用到才載（低畫質完全不碰，畫法跟以前一模一樣）。載入失敗就退回一般畫面。
    var fx = null, fxLoading = false;
    var FINAL_SHADER = {
      uniforms: { tDiffuse: { value: null }, uTime: { value: 0 }, uVig: { value: 0.35 }, uGrain: { value: 0.03 } },
      vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: 'uniform sampler2D tDiffuse; uniform float uTime, uVig, uGrain; varying vec2 vUv;' +
        'float hash(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }' +
        'void main() { vec4 c = texture2D(tDiffuse, vUv); float r = length(vUv - 0.5) * 1.414;' +
        ' c.rgb *= 1.0 - uVig * smoothstep(0.45, 1.05, r);' +
        ' c.rgb += (hash(vUv * 917.0 + fract(uTime * 7.3) * 61.0) - 0.5) * uGrain; gl_FragColor = c; }'
    };
    function loadFx() {
      if (fx !== null || fxLoading) return; fxLoading = true;
      var B = THREE_BASE + '/examples/jsm/postprocessing/';
      Promise.all(['EffectComposer', 'RenderPass', 'UnrealBloomPass', 'OutputPass', 'ShaderPass'].map(function (n) { return import(B + n + '.js/+esm'); }))
        .then(function (m) {
          // 泛光要 HDR（亮度超過 1）：需要 WebGL2 而且能畫到半浮點貼圖；不支援就直接用一般畫面
          var caps = renderer.capabilities, ext = renderer.extensions;
          if (!caps.isWebGL2 || !(ext.has('EXT_color_buffer_half_float') || ext.has('EXT_color_buffer_float'))) { fx = false; console.warn('這台電腦的 WebGL 不支援後製需要的半浮點畫布，改用一般畫面'); return; }
          var w = Math.max(1, cvs.width), h = Math.max(1, cvs.height);
          var rt = new THREE.WebGLRenderTarget(w, h, { type: THREE.HalfFloatType, samples: Math.min(4, caps.maxSamples || 0) });   // 多重取樣：後製時也有反鋸齒
          var comp = new m[0].EffectComposer(renderer, rt); comp.setPixelRatio(1);
          comp.addPass(new m[1].RenderPass(scene, camera));
          var bloom = new m[2].UnrealBloomPass(new THREE.Vector2(w, h), 0.5, 0.2, 3.0); comp.addPass(bloom);
          bloom.compositeMaterial.uniforms.bloomFactors.value = [1.0, 0.55, 0.22, 0.07, 0.02];   // 光暈集中在亮點附近，不要整台笨笨都罩一層藍
          comp.addPass(new m[3].OutputPass());
          var fin = new m[4].ShaderPass(FINAL_SHADER); comp.addPass(fin);
          fx = { comp: comp, bloom: bloom, fin: fin, w: w, h: h, checked: false };
          lastActive = performance.now();
        })
        .catch(function (e) { fx = false; console.warn('後製效果載入失敗，改用一般畫面：' + e.message); })
        .then(function () { fxLoading = false; });
    }
    // 泛光只想讓「會發光的東西」亮起來：開後製時把燈、LED、燈條、外圈燈環調亮（HDR），門檻設高（3，晚上車頭燈照到的上蓋也不會糊掉），亮面外殼反射的環境光才不會糊成一片
    var GB = 1, GLOW_C = new THREE.Color('#38bdf8'), LAMP_C = new THREE.Color('#fff4dc');
    function glowBoost(on) {
      var g = on ? 4 : 1; if (g === GB) return; GB = g;
      lampOn.color.copy(LAMP_C).multiplyScalar(on ? 4 : 1); glowMat.color.copy(GLOW_C);
    }
    function disposeFx() {                 // 降到低畫質：把後製的畫布、泛光的貼圖都還給 GPU；回到中／高時再建一次
      if (!fx) return;
      fx.comp.passes.forEach(function (ps) { if (ps.dispose) ps.dispose(); });
      fx.comp.dispose ? fx.comp.dispose() : (fx.comp.renderTarget1.dispose(), fx.comp.renderTarget2.dispose());
      fx = null;
    }
    function renderFrame(T, dt) {
      if (quality === 'low' && fx) disposeFx();
      glowBoost(!!fx && quality !== 'low');
      if (quality === 'low' || fx === false) { renderer.render(scene, camera); return; }
      if (!fx) { loadFx(); renderer.render(scene, camera); return; }
      if (fx.w !== cvs.width || fx.h !== cvs.height) { fx.w = cvs.width; fx.h = cvs.height; fx.comp.setSize(fx.w, fx.h); }   // 畫布大小（全螢幕上限、錄影）跟著變
      var cc = cam === 'cctv', dim = dark || night;
      fx.bloom.strength = dim ? 0.75 : 0.5; fx.bloom.threshold = 3.0;
      fx.fin.uniforms.uTime.value = T; fx.fin.uniforms.uVig.value = cc ? 0.7 : dim ? 0.5 : 0.32; fx.fin.uniforms.uGrain.value = cc ? 0.075 : 0.03;
      if (!fx.checked) {                    // 第一張後製畫面：有 GL 錯誤（畫布建不起來之類）就放棄後製、改回一般畫面
        var gl = renderer.getContext(); while (gl.getError() !== gl.NO_ERROR) { /* 先清掉之前留下的錯誤 */ }
        fx.comp.render(dt); fx.checked = true;
        if (gl.getError() !== gl.NO_ERROR) { console.warn('後製畫面出錯，改用一般畫面'); disposeFx(); fx = false; glowBoost(false); renderer.render(scene, camera); }
        return;
      }
      fx.comp.render(dt);
    }
    var clock = new THREE.Clock(), fwd = new THREE.Vector3(), tmp = new THREE.Vector3(), pivot = new THREE.Vector3(), lastSmoke = 0, lastSpark = 0, lastFlame = 0, lastCrack = 0, lastAlarm = 0,
        lastActive = 0, lastRender = 0, frames = 0, statsAt = 0, lastSt = null, wantPos = new THREE.Vector3();
    // 畫布大小（v10）：3D 畫面佔滿整個遊戲視窗——主機有高度就照主機的大小；舊版面沒有高度時用 5:3。
    // 繪圖緩衝區自己算（像素比固定 1、setSize 不改 CSS），最寬 FS_MAX_BUFFER_W，錄影就是剛好這個大小。
    function fitCanvas(now) {
      var win = cvs.ownerDocument.defaultView || window;
      var W = host.clientWidth || 640, H = host.clientHeight > 80 ? host.clientHeight : Math.round(W * 0.6);
      var pr = Math.min(Q.pr, win.devicePixelRatio || 1, FS_MAX_BUFFER_W / W);
      var bw = Math.max(1, Math.floor(W * pr + 1e-6)), bh = Math.max(1, Math.floor(H * pr + 1e-6));
      if (cvs.width === bw && cvs.height === bh) return;
      if (renderer.getPixelRatio() !== 1) renderer.setPixelRatio(1);
      renderer.setSize(bw, bh, false); camera.aspect = W / H; camera.updateProjectionMatrix(); lastActive = now;
    }
    function ease(k) { return k < 0.5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2; }
    var loopRaf = 0, loopWin = null;
    function loop() {
      var win = cvs.ownerDocument.defaultView || window;     // 彈出視窗後要用新視窗的 rAF
      loopWin = win;
      loopRaf = win.requestAnimationFrame(loop);
      var dt = Math.min(clock.getDelta(), 0.05), now = performance.now(), T = clock.elapsedTime;
      if (!cvs.isConnected || cvs.offsetParent === null) {               // 畫面被藏起來（主畫面、別的分頁）：完全不畫
        if (REC && now - REC.lastFrame > 5000) stopRec('遊戲畫面被關掉了，自動停止錄影');
        return;
      }
      if (REC) {                                                          // 🎬 錄影中：每張都要畫（不降速）；有開自動換機位時導播定時換
        lastActive = now;
        if (REC.every > 0 && now - REC.lastCut > REC.every) { var ci = CUT_ORDER.indexOf(cam); setCam(CUT_ORDER[(ci + 1) % CUT_ORDER.length], true); REC.lastCut = now; }
      }
      fitCanvas(now);
      if (now - lastActive > 1500 && now - lastRender < 110) { throttled = true; return; }   // 沒東西在動：降到每秒約 9 張（省電、不燙）
      // 計時動畫
      for (var i = tweens.length - 1; i >= 0; i--) {
        var tw = tweens[i], k = Math.min(1, (now - tw.t0) / tw.dur); tw.fn(k);
        if (k >= 1) { tweens.splice(i, 1); if (tw.done) tw.done(); }
      }
      // 笨笨的位置：連續移動（30 幀）＋撞擊位移；掉洞時由 override 接手
      if (override) {
        if (override.fn(now)) { robot.visible = !override.hide; override = null; motion.jump(target.x, target.z, target.f * Math.PI / 2); }
      } else {
        if (bump.pending && !motion.moving()) { startBump(bump.pending); bump.pending = null; }
        var bk = Math.min(1, (now - bump.t0) / bump.dur);
        bump.off.lerpVectors(bump.from, bump.to, ease(bk));
        var mp = motion.at(Date.now());
        if (mp) { robot.position.set(mp.x + bump.off.x, 0, mp.y + bump.off.z); robot.rotation.y = -mp.r; }
        if (spin.dur) { var sk = Math.min(1, (now - spin.t0) / spin.dur); robot.rotation.y += spin.amt * (1 - ease(sk)); if (sk >= 1) spin.dur = 0; }
      }
      bump.squash = Math.max(0, bump.squash - dt * 4);
      var busy = motion.moving() || driving;
      if (!wrecked) {
        body.scale.set(1 + bump.squash * 0.08, 1 - bump.squash * 0.12, 1 - bump.squash * 0.1);
        if (!override) body.position.y = busy ? Math.sin(T * 30) * 0.003 : 0;
        brushes.forEach(function (b, i) { b.rotation.y += (i ? -1 : 1) * dt * (vac ? 40 : busy ? 22 : 3); });
        lidar.rotation.y += dt * (busy ? 9 : 2);
        ringMat.emissiveIntensity = (GB > 1 ? GB * 0.9 : 1) * (thinking ? 1 + Math.sin(T * 6) * 0.9 : dmg ? (Math.random() < 0.03 * dmg ? 0.05 : 1.6) : 1.6);
      }
      hum(vac && busy && !wrecked);
      // 狀態燈慢慢呼吸（受損時變紅、閃得比較快）、底部燈條和地上的光暈跟著一起；夜間／停電時光暈比較明顯
      var breath = 0.5 + 0.5 * Math.sin(T * (dmg ? 5 : 2.2));
      ledMat.emissive.copy(dmg >= 3 ? LED_RED : dmg ? LED_AMBER : LED_GREEN); ledMat.emissiveIntensity = wrecked ? 0 : (0.4 + 2.2 * breath) * GB;
      glowMat.opacity = wrecked ? 0.15 : 0.55 + 0.4 * breath; glowMat.color.copy(GLOW_C).multiplyScalar(GB > 1 ? GB * 1.2 : 1);
      floorGlow.visible = fine && !wrecked; floorGlowMat.opacity = (dark || night ? 0.5 : 0.16) * (0.6 + 0.4 * breath);
      // 受損 5 級：1 冒煙 → 2 噴火花 → 3 濃煙＋燈號亂閃 → 4 起火 → 5 過熱紅光＋警報＋抖動；殘骸一直冒黑煙
      if ((dmg >= 1 || wrecked) && robot.visible !== false && now - lastSmoke > (wrecked ? 70 : dmg >= 3 ? 75 : dmg >= 2 ? 150 : 220)) {
        lastSmoke = now;
        smokePuff(wrecked ? robot.position.clone().add(V(0, 0.1, 0)) : robot.position.clone().add(V(0.05, 0.2, 0.08)), wrecked || dmg >= 3, wrecked || dmg >= 4);
      }
      if (!wrecked && dmg >= 2 && now - lastSpark > (dmg >= 3 ? 450 : 900) + Math.random() * 700) {
        lastSpark = now; sparks(robot.position.clone().add(V(rr(0.15), 0.18, rr(0.15))), 4 + dmg * 2, '#ffe08a', 1.4); if (dmg <= 3) sfx('crackle');
      }
      if (!wrecked && dmg >= 4 && robot.visible !== false) {
        if (now - lastFlame > 45) {
          lastFlame = now;
          emit({ pos: robot.position.clone().add(V(rr(0.12), 0.17, rr(0.12))), vel: V(rr(0.06), 0.55 + Math.random() * 0.4, rr(0.06)),
                 color: Math.random() < 0.5 ? '#ffb347' : '#ff5a1f', size0: 0.13, size1: 0.02, life: 0.55, alpha: 0.9, add: true, grav: -0.3 });
        }
        fireLight.intensity = 1.6 + Math.random() * 1.4;
        if (now - lastCrack > 700 + Math.random() * 900) { lastCrack = now; sfx('fire'); }
      } else fireLight.intensity = 0;
      if (!wrecked && dmg >= 5) {
        var pulse = 0.5 + 0.5 * Math.sin(T * 9);
        shellMat.emissive.setRGB(0.55 * pulse, 0.02, 0); body.rotation.z = Math.sin(T * 40) * 0.02; body.rotation.x = Math.cos(T * 37) * 0.015;
        if (now - lastAlarm > 900) { lastAlarm = now; sfx('alarm'); }
      } else if (!wrecked) { shellMat.emissive.setRGB(0, 0, 0); body.rotation.z = 0; body.rotation.x = 0; }
      // 粒子
      for (var j = parts.length - 1; j >= 0; j--) {
        var s = parts[j], u = s.userData; u.life += dt; var k2 = u.life / u.max;
        if (k2 >= 1) { scene.remove(s); s.material.dispose(); parts.splice(j, 1); continue; }
        u.v.y -= u.g * dt; if (u.drag) u.v.multiplyScalar(Math.max(0, 1 - u.drag * dt));
        s.position.addScaledVector(u.v, dt); if (s.position.y < 0.01 && u.g) { s.position.y = 0.01; u.v.y *= -0.3; }
        s.scale.setScalar(u.s0 + (u.s1 - u.s0) * k2); s.material.opacity = u.a * (1 - k2);
      }
      // 爆炸碎片（重力、落地彈跳）
      debris.forEach(function (d) {
        if (d.rest) return;
        d.v.y -= (d.slow ? 3 : 9.8) * dt; if (d.slow && d.v.y < -0.8) { d.v.y = -0.8; d.v.x *= 0.98; d.v.z *= 0.98; }
        d.o.position.addScaledVector(d.v, dt);
        d.o.rotation.x += d.w.x * dt; d.o.rotation.y += d.w.y * dt; d.o.rotation.z += d.w.z * dt;
        if (d.o.position.y < d.r) { d.o.position.y = d.r; d.v.y *= -0.35; d.v.x *= 0.6; d.v.z *= 0.6; d.w.multiplyScalar(0.6); if (Math.abs(d.v.y) < 0.4) d.rest = true; }
      });
      // 寵物、小強
      ['cat', 'dog', 'roach'].forEach(function (kd) {
        pets[kd].forEach(function (p) {
          if (!p.target) return;
          tmp.subVectors(p.target, p.g.position); tmp.y = 0; var d = tmp.length();
          if (d > 0.03) {
            p.g.position.addScaledVector(tmp, Math.min(1, dt * (p.roach ? 7 : 2.5)));
            p.g.rotation.y = Math.atan2(tmp.x, tmp.z) + (p.roach ? Math.PI : 0);
            if (p.walk && !p.walk.isRunning()) { if (p.idle) p.idle.stop(); p.walk.play(); }
          } else if (p.idle && !p.idle.isRunning()) { if (p.walk) p.walk.stop(); p.idle.play(); }
          if (p.hop) { p.hop = Math.max(0, p.hop - dt * 2.5); p.g.position.y = Math.sin(p.hop * Math.PI) * 0.35; }
          if (p.roach) { p.g.userData.anim(T); p.g.position.x += Math.sin(T * 40) * 0.002; }
          stepPet(p, dt, now);             // mixer.update ＋ 迷因演出（骨頭要在 mixer 之後轉）
        });
      });
      if (riderCat) { stepPet(riderCat, dt, now); if (riderCat.hop) { riderCat.hop = Math.max(0, riderCat.hop - dt * 2.5); riderCat.g.position.y = 0.16 + Math.sin(riderCat.hop * Math.PI) * 0.3; } }
      stepChars(now, dt); stepBackrooms(now); checkTung(now);
      Object.keys(dynObjs).forEach(function (k3) { var o = dynObjs[k3]; if (o.userData.anim) o.userData.anim(T); });
      fans.forEach(function (f) { f.rotation.y += dt * (dark ? 0 : 4); });
      if (motes) {                                      // 空氣中慢慢飄的灰塵微粒（只在房間裡的相機看得到）
        motes.pts.visible = !dark && cam !== 'top';
        shaftMeshes.forEach(function (m) { m.visible = !dark && !night; });          // 晚上、停電：沒有陽光
        shaftMat.opacity = cam === 'cctv' ? 0.3 : 0.4;                               // 監視器常裝在窗邊角落，光束太近會糊掉
        if (motes.pts.visible) {
          motes.base.forEach(function (b, i) {
            motes.pos[i * 3] = b[0] + Math.sin(T * 0.21 + b[3]) * 0.25; motes.pos[i * 3 + 1] = b[1] + Math.sin(T * 0.13 + b[3] * 2) * 0.15;
            motes.pos[i * 3 + 2] = b[2] + Math.cos(T * 0.17 + b[3]) * 0.25;
          });
          motes.pts.geometry.attributes.position.needsUpdate = true;
          if (motes.col) {                              // 光束裡的微粒會一閃一閃（像陽光裡的灰塵）；晚上沒有陽光就跟一般的一樣暗
            var ca = motes.col.array, sun1 = !night && !dark;
            motes.cols.forEach(function (k, i) {
              var kk = !sun1 ? 0.22 : k > 1 ? k * (0.55 + 0.9 * Math.pow(0.5 + 0.5 * Math.sin(T * 2.3 + motes.base[i][3] * 7), 6)) : k;
              ca[i * 3] = motes.c0.r * kk; ca[i * 3 + 1] = motes.c0.g * kk; ca[i * 3 + 2] = motes.c0.b * kk;
            });
            motes.col.needsUpdate = true;
          }
        }
      }
      // 地震：家具和燈跟著晃
      var qk = quakeT ? (now - quakeT) / 1800 : 1;
      furnGroups.forEach(function (g) { g.children[0].rotation.z = qk < 1 ? Math.sin(T * 25 + g.position.x) * 0.06 * (1 - qk) : 0; });
      // 剖面：俯瞰時牆降低、天花板和牆上的裝飾藏起來
      cut += ((cam === 'top' ? CUT_H / WALL_H : 1) - cut) * Math.min(1, dt * 6);
      wallGroup.scale.y = cut; decor.visible = cut > 0.9; ceilGroup.visible = cut > 0.95;
      // 吸過的痕跡
      if (trail && vac && !wrecked && !override) {
        var px = (robot.position.x + 0.5) * 16, pz = (robot.position.z + 0.5) * 16;
        if (trail.last) {
          var dx = px - trail.last[0], dz = pz - trail.last[1];
          if (dx * dx + dz * dz > 4) {
            var g = trail.g; g.save(); g.translate(px, pz); g.rotate(Math.atan2(dz, dx)); g.fillStyle = 'rgba(255,255,255,0.09)';
            g.fillRect(-Math.hypot(dx, dz) - 1, -5, Math.hypot(dx, dz) + 2, 10); g.restore(); trail.last = [px, pz]; trail.dirty = true;
          }
        } else trail.last = [px, pz];
      } else if (trail) trail.last = null;
      if (trail && trail.dirty && now - trail.at > 120) { trail.t.needsUpdate = true; trail.dirty = false; trail.at = now; }
      // 相機
      fwd.set(-Math.sin(robot.rotation.y), 0, -Math.cos(robot.rotation.y));
      var wantPos, wantLook, snap = false;
      var rp = robot.position.clone(); if (rp.y < 0) rp.y = 0;
      if (cam === 'follow') {   // 第三人稱：跟在笨笨背後；後面是牆就把相機拉近（不會穿牆）
        pivot.copy(rp).add(V(0, 0.85, 0));
        wantPos = rp.clone().addScaledVector(fwd, -1.9).add(V(0, 1.3, 0));
        tmp.subVectors(wantPos, pivot); var L0 = tmp.length(); tmp.normalize();
        raycaster.set(pivot, tmp); raycaster.far = L0;
        var hit = raycaster.intersectObjects(wallMeshes, false)[0], ratio = 1;
        if (hit) { var dd = Math.max(0.25, hit.distance - 0.22); ratio = dd / L0; wantPos = pivot.clone().addScaledVector(tmp, dd); wantPos.y += (1 - ratio) * 0.9; }
        // 相機被牆擋住拉近時，改看笨笨前面一點點（不然笨笨會跑到畫面外）
        // v10：對話框疊在畫面下方，看的點拉近一點，讓笨笨在畫面約 65% 高的地方（不會被對話框蓋住）
        wantLook = rp.clone().addScaledVector(fwd, 0.3 + 0.45 * ratio).add(V(0, 0.1 * ratio, 0));
      } else if (cam === 'eye') {
        wantPos = rp.clone().addScaledVector(fwd, 0.22).add(V(0, 0.3, 0));
        wantLook = rp.clone().addScaledVector(fwd, 3).add(V(0, 0.22, 0)); snap = true;
      } else if (cam === 'cctv') {
        var room = roomAt[target.x + ',' + target.z] || '客廳', b = roomBox[room] || { x0: 0, y0: 0, x1: house.w - 1, y1: house.h - 1 };
        var corners = [[b.x0, b.y0], [b.x1, b.y0], [b.x0, b.y1], [b.x1, b.y1]].filter(function (c) { return roomAt[c[0] + ',' + c[1]] === room; });
        var c0 = corners.length ? corners[cctvPick % corners.length] : [b.x0, b.y0], ccx = (b.x0 + b.x1) / 2, ccz = (b.y0 + b.y1) / 2;
        wantPos = V(c0[0] + (c0[0] < ccx ? -0.4 : 0.4), WALL_H - 0.25, c0[1] + (c0[1] < ccz ? -0.4 : 0.4));
        wantLook = rp.clone().add(V(0, 0.1, 0)); snap = true;
        rec.textContent = (REC ? '● REC   CAM-' : '📹 LIVE   CAM-') + room + '   ' + new Date().toLocaleString('zh-TW', { hour12: false });
      } else {
        wantPos = center.clone().add(V(Math.sin(yaw) * dist * 0.62, dist * 0.8, Math.cos(yaw) * dist * 0.62));
        wantLook = center;
      }
      var kk = camPos.lengthSq() ? Math.min(1, dt * (snap ? 12 : 5)) : 1;
      camPos.lerp(wantPos, kk); camLook.lerp(wantLook, kk);
      if (cam !== 'top' && camPos.y > WALL_H - 0.12) camPos.y = WALL_H - 0.12;
      camera.position.copy(camPos);
      var sh = shake.amp * Math.max(0, 1 - (now - shake.t0) / (shake.dur * 1000));
      if (sh > 0.001) camera.position.add(V(rr(sh), rr(sh * 0.6), rr(sh)));
      camera.fov = cam === 'eye' ? 78 : cam === 'cctv' ? 70 : 62; camera.updateProjectionMatrix();
      camera.lookAt(camLook);
      // 擋在相機前面的家具變透明
      var cx0 = camPos.x, cz0 = camPos.z, sx = robot.position.x - cx0, sz = robot.position.z - cz0, sl = sx * sx + sz * sz || 1;
      furnGroups.forEach(function (o) {
        var t = Math.max(0, Math.min(1, ((o.position.x - cx0) * sx + (o.position.z - cz0) * sz) / sl));
        var ddx = o.position.x - (cx0 + sx * t), ddz = o.position.z - (cz0 + sz * t);
        var near = cam !== 'top' && cam !== 'cctv' ? Math.hypot(ddx, ddz) < 0.8 || Math.hypot(o.position.x - cx0, o.position.z - cz0) < 1.2 : false;
        if (o.userData.faded === near) return; o.userData.faded = near;
        o.traverse(function (m) {
          if (!m.isMesh) return;
          (Array.isArray(m.material) ? m.material : [m.material]).forEach(function (mt) { mt.transparent = near; mt.opacity = near ? 0.2 : 1; mt.depthWrite = !near; });
        });
      });
      renderFrame(T, dt);
      if (REC) recFrame(now);
      lastRender = now; frames++;
      var moving = motion.moving() || driving || parts.length || tweens.length || override || spin.dur || thinking || (dmg && !wrecked) ||
        debris.some(function (d) { return !d.rest; }) || camPos.distanceToSquared(wantPos) > 0.0004 ||
        ['cat', 'dog', 'roach'].some(function (k) { return pets[k].some(function (pt) { return pt.target && pt.g.position.distanceToSquared(pt.target) > 0.001; }); });
      if (moving) lastActive = now;
      if (now - statsAt > 500) {
        var fps = frames * 1000 / (now - statsAt); frames = 0; statsAt = now;
        autoTune(fps, now); throttled = false;
        if (stats.style.display !== 'none') {
          var inf = renderer.info;
          stats.textContent = 'FPS ' + fps.toFixed(0) + (now - lastActive > 1500 ? '（閒置）' : '') + '\n繪圖 ' + inf.render.calls + ' 次／' +
            Math.round(inf.render.triangles / 1000) + 'k 三角形\n幾何 ' + inf.memory.geometries + '／貼圖 ' + inf.memory.textures + '\n畫質：' +
            (qmode === 'auto' ? '自動（' + Q.label + '）' : Q.label);
        }
      }
    }
    // v10 畫質「自動」：每 0.5 秒量一次 FPS（只量「有東西在動、沒降速、分頁在前景」的時候）。
    // 連續 1.5 秒低於 40 → 降一級；連續 8 秒都 ≥ 55 → 升一級。剛降下來的那一級 60 秒內不再升回去（避免忽高忽低）。
    var throttled = false, autoSlow = 0, autoFast = 0, autoHold = 0, autoBan = {};
    function autoTune(fps, now) {
      var doc = cvs.ownerDocument;
      if (qmode !== 'auto' || REC || throttled || now < autoHold || now - lastActive > 1500 || (doc && doc.hidden)) { autoSlow = autoFast = 0; return; }
      var i = QORDER.indexOf(quality);
      if (fps < 40) { autoFast = 0; autoSlow++; } else if (fps >= 55) { autoSlow = 0; autoFast++; } else { autoSlow = autoFast = 0; }
      if (autoSlow >= 3 && i > 0) {
        autoBan[quality] = now + 60000; applyTier(QORDER[i - 1]);
        hint.textContent = '⚙️ 畫面有點卡：自動把畫質調成「' + Q.label + '」（⚙️ 設定可以手動選）';
      } else if (autoFast >= 16 && i < QORDER.length - 1 && !(autoBan[QORDER[i + 1]] > now)) {
        applyTier(QORDER[i + 1]);
        hint.textContent = '⚙️ 畫面很順：自動把畫質調成「' + Q.label + '」';
      } else return;
      autoSlow = autoFast = 0;
      if (root.__bendanMarkQuality) root.__bendanMarkQuality();
    }
    // 畫質切換：q = 'auto'（自動）或 low／mid／high（手動固定）。存在 localStorage，下次開遊戲沿用
    function setQuality(q) {
      if (q !== 'auto' && !QUALITY[q]) return qmode;
      qmode = q; autoSlow = autoFast = 0; autoBan = {};
      try { localStorage.setItem('bendan-quality', q); } catch (e) {}
      if (q === 'auto') { autoHold = performance.now() + 3000; hint.textContent = '⚙️ 畫質：自動（依電腦速度調整，目前「' + Q.label + '」）'; return qmode; }
      applyTier(q);
      hint.textContent = '⚙️ 畫質：' + Q.label + '（低＝不要陰影、最省；中＝一般；高＝最漂亮）';
      return qmode;
    }
    // 套用某一級畫質：像素比、陰影、燈光、家具投影；燈光和家具要重建靜態場景
    function applyTier(q) {
      quality = q; Q = QUALITY[q];
      // 像素比：下一幀 fitCanvas 會照新的 Q.pr 調整繪圖緩衝區
      renderer.shadowMap.enabled = Q.shadow > 0; robotBlob.visible = !renderer.shadowMap.enabled;
      if (sun.shadow.map) { sun.shadow.map.dispose(); sun.shadow.map = null; }
      sun.shadow.mapSize.set(Q.shadow || 512, Q.shadow || 512);
      scene.traverse(function (o) { if (o.material) (Array.isArray(o.material) ? o.material : [o.material]).forEach(function (m) { m.needsUpdate = true; }); });
      if (lastSt) { staticKey = ''; update(lastSt); }
      lastActive = performance.now(); autoHold = lastActive + 3000;      // 重建場景、編譯 shader 會卡一下：先不量
    }
    // ---------- 🎬 錄影（v9.2）：3D 畫面＋字幕＋音效錄成影片檔；錄影時「導播」每隔幾秒自動換機位 ----------
    // 錄的是另一張畫布（畫布不到 1280 寬時 1280×768；v10 滿版遊戲視窗＝3D 畫布的實際大小，例如 1920×1080）：每張 3D 畫面畫好後貼上去，
    // 再疊上錄影時間、機位、主人的指令和笨笨的回話（字幕）。寬 ≥ REC_BIG_W 時用 60 fps、16 Mbps，其他維持 30 fps、5 Mbps。
    // 音效（WebAudio）一起錄；笨笨的語音（瀏覽器的 speechSynthesis）抓不到，所以靠字幕。
    var REC = null, lastRec = null, lastRecUrl = null, cctvPick = 0, autoCut = true;
    var CUT_ORDER = ['follow', 'cctv', 'eye', 'top'];          // 導播換機位的順序（就是 🎥 的四個機位）
    var REC_TYPES = ['video/mp4;codecs=avc1.42E01E,mp4a.40.2', 'video/mp4', 'video/webm;codecs=vp9,opus', 'video/webm;codecs=vp8,opus', 'video/webm'];
    var REC_MAX_MS = 10 * 60 * 1000;                            // 最長 10 分鐘（約 375 MB 以內；大畫面 16 Mbps 約 1.2 GB），避免把記憶體吃光
    var REC_W = 1280, REC_H = 768, REC_FPS = 30, REC_BPS = 5000000;
    var REC_BIG_W = 1600, REC_BIG_FPS = 60, REC_BIG_BPS = 16000000;
    function setAutoCut(on) {
      autoCut = !!on;
      if (REC) REC.every = autoCut ? 5000 : 0;
      root.classList.toggle('bd-cam-locked', !autoCut);
      toast(autoCut ? '🎥 錄影機位：每 5 秒自動換機位' : '🔒 錄影機位：已鎖定目前視角（不自動切換）', 4000);
      return autoCut;
    }
    function startRec(every) {
      if (REC) return true;
      if (!cvs.isConnected || cvs.offsetParent === null) { toast('🎬 先按「▶ 開始遊戲」，看到 3D 畫面再錄影。', 6000); return false; }
      var doc = cvs.ownerDocument, win = doc.defaultView || window, MR = win.MediaRecorder || window.MediaRecorder;
      var fs = root.classList.contains('bd-fs') || cvs.width > REC_W, c = doc.createElement('canvas');   // v10 遊戲視窗本來就滿版：畫布比 1280 寬就照實際大小錄
      c.width = fs ? cvs.width : REC_W; c.height = fs ? cvs.height : REC_H;
      if (!c.captureStream || !MR) { toast('😵 這個瀏覽器不能錄影：請用新版 Chrome 或 Edge。', 8000); return false; }
      var type = REC_TYPES.filter(function (t) { return MR.isTypeSupported(t); })[0] || '';
      var big = c.width >= REC_BIG_W, bps = big ? REC_BIG_BPS : REC_BPS;
      var stream = c.captureStream(big ? REC_BIG_FPS : REC_FPS), a = actx();
      if (a && a.createMediaStreamDestination) {                 // 音效：主音軌多接一條到錄影
        if (!a.__recDest) { a.__recDest = a.createMediaStreamDestination(); out(a).connect(a.__recDest); }
        a.__recDest.stream.getAudioTracks().forEach(function (t) { stream.addTrack(t); });
      }
      var mr;
      try { mr = new MR(stream, type ? { mimeType: type, videoBitsPerSecond: bps } : { videoBitsPerSecond: bps }); }
      catch (e) { toast('😵 錄影啟動失敗：' + e.message, 8000); return false; }
      var t0 = performance.now();
      var cutMs = every === 0 ? 0 : (every === undefined ? (autoCut ? 5000 : 0) : Math.max(2, every) * 1000);
      var R0 = REC = { canvas: c, g: c.getContext('2d'), mr: mr, chunks: [], type: mr.mimeType || type || 'video/webm', t0: t0,
                       cam0: cam, lastCut: t0, lastFrame: t0, every: cutMs, sayN: null, cmdN: null, badgeAt: 0 };
      mr.ondataavailable = function (e) { if (e.data && e.data.size) R0.chunks.push(e.data); };
      mr.onstop = function () { saveRec(R0); };
      mr.start(1000);
      root.classList.add('bd-recording'); recBadge.style.display = 'block'; recDone.style.display = 'none';
      if (bot.st) { R0.sayN = bot.st.sayN; R0.cmdN = bot.st.cmdN; }   // 開始錄之前的對話不要當字幕
      lastActive = t0;
      return true;
    }
    function stopRec(why) {
      if (!REC) return false;
      var R0 = REC; REC = null;
      R0.seconds = (performance.now() - R0.t0) / 1000; R0.why = why || '';
      root.classList.remove('bd-recording'); recBadge.style.display = 'none';
      if (R0.every > 0 && R0.cam0 && cam !== R0.cam0) setCam(R0.cam0, true);
      try { R0.mr.stop(); } catch (e) { saveRec(R0); }
      R0.mr.stream.getVideoTracks().forEach(function (t) { t.stop(); });
      return false;
    }
    function saveRec(R0) {
      if (R0.saved) return; R0.saved = true;
      var doc = cvs.ownerDocument, win = doc.defaultView || window, ext = /mp4/.test(R0.type) ? 'mp4' : 'webm';
      var blob = new Blob(R0.chunks, { type: R0.type.split(';')[0] }), d = new Date();
      function p2(n) { return ('0' + n).slice(-2); }
      var lv = ((bot.st && bot.st.lv) || '').replace(/[\\/:*?"<>|\s｜]+/g, '');
      var name = '笨笨掃地機_' + (lv ? lv + '_' : '') + d.getFullYear() + p2(d.getMonth() + 1) + p2(d.getDate()) + '-' +
                 p2(d.getHours()) + p2(d.getMinutes()) + p2(d.getSeconds()) + '.' + ext;
      var mb = (blob.size / 1000000).toFixed(1), secs = Math.round(R0.seconds || 0);
      if (lastRecUrl) (win.URL || URL).revokeObjectURL(lastRecUrl);
      lastRecUrl = (win.URL || URL).createObjectURL(blob);
      lastRec = { name: name, bytes: blob.size, type: R0.type, seconds: R0.seconds, why: R0.why, blob: blob };
      var link = doc.createElement('a'); link.href = lastRecUrl; link.download = name;
      link.textContent = '⬇️ 下載剛剛的錄影（' + secs + ' 秒，' + mb + ' MB）';
      recDone.innerHTML = ''; recDone.appendChild(link); recDone.style.display = 'block';
      try { link.click(); } catch (e) {}
      toast('🎬 錄好了：' + name + '（' + secs + ' 秒，' + mb + ' MB）' + (R0.why ? '｜' + R0.why : '') +
            '。沒有自動下載的話，按 3D 畫面右下角的「⬇️ 下載剛剛的錄影」；瀏覽器說「無法安全下載」時選「保留」。', 12000);
    }
    var cctvMaskCvs = null;
    function cctvMask(W, H) {                                    // 掃描線＋暗角（同一個大小只做一次）
      if (cctvMaskCvs && cctvMaskCvs.width === W && cctvMaskCvs.height === H) return cctvMaskCvs;
      var c = cvs.ownerDocument.createElement('canvas'); c.width = W; c.height = H;
      var g = c.getContext('2d'); g.fillStyle = 'rgba(0,0,0,0.08)';
      for (var y = 0; y < H; y += 4) g.fillRect(0, y, W, 2);
      var v = g.createRadialGradient(W / 2, H / 2, H * 0.35, W / 2, H / 2, W * 0.62);
      v.addColorStop(0, 'rgba(0,0,0,0)'); v.addColorStop(1, 'rgba(0,0,0,0.45)'); g.fillStyle = v; g.fillRect(0, 0, W, H);
      return (cctvMaskCvs = c);
    }
    function camLabel() {
      var t = ''; CAMS.forEach(function (k) { if (k[0] === cam) t = k[1]; });
      if (cam === 'cctv') t += '  CAM-' + (roomAt[target.x + ',' + target.z] || '客廳');
      return t;
    }
    function pill(g, text, x, y, size, color, align) {         // 半透明黑底的小標籤
      g.font = 'bold ' + size + 'px system-ui, -apple-system, "PingFang TC", "Noto Sans TC", sans-serif';
      var w = g.measureText(text).width, pad = size * 0.45, x0 = align === 'right' ? x - w - pad * 2 : x;
      g.fillStyle = 'rgba(0,0,0,0.55)'; g.fillRect(x0, y, w + pad * 2, size + pad * 1.4);
      g.fillStyle = color; g.textAlign = 'left'; g.textBaseline = 'top'; g.fillText(text, x0 + pad, y + pad * 0.7);
    }
    function wrapText(g, text, maxW) {
      var lines = [], line = '';
      Array.from(text).forEach(function (ch) {
        if (line && g.measureText(line + ch).width > maxW) { lines.push(line); line = ch; } else line += ch;
      });
      if (line) lines.push(line);
      return lines.slice(0, 3);
    }
    function recFrame(now) {
      var R0 = REC, g = R0.g, W = R0.canvas.width, H = R0.canvas.height, st = bot.st || {};
      // 監視器的黑白掃描線在畫面上是 CSS 效果，錄影畫布要自己畫一次
      g.filter = cam === 'cctv' ? 'grayscale(0.45) contrast(1.15) brightness(1.05)' : 'none';
      // 遊戲畫面的長寬比會跟著視窗變：裁掉多出來的部分（不要壓扁），填滿 1280×768 的錄影畫布
      var cw = cvs.width, ch = cvs.height, sx = 0, sy = 0, sw = cw, sh = ch;
      if (cw / ch > W / H) { sw = ch * W / H; sx = (cw - sw) / 2; } else { sh = cw * H / W; sy = (ch - sh) / 2; }
      try { g.drawImage(cvs, sx, sy, sw, sh, 0, 0, W, H); } catch (e) { g.filter = 'none'; return; }
      g.filter = 'none';
      if (cam === 'cctv') g.drawImage(cctvMask(W, H), 0, 0);
      R0.lastFrame = now;
      if (st.cmdN !== R0.cmdN) { R0.cmdN = st.cmdN; R0.cmd = st.cmd || ''; R0.cmdAt = now; }
      if (st.sayN !== R0.sayN) { R0.sayN = st.sayN; R0.say = st.say || ''; R0.sayAt = now; }
      var sec = Math.floor((now - R0.t0) / 1000), tc = Math.floor(sec / 60) + ':' + ('0' + sec % 60).slice(-2);
      var ks = W / REC_W;                                                  // 字的大小跟著錄影寬度放大（1920 寬＝1.5 倍）
      pill(g, '● REC ' + tc + '   ' + camLabel(), 18 * ks, 16 * ks, 22 * ks, '#ff5a5a');
      pill(g, '🧹 笨笨掃地機' + (st.lv ? '｜' + st.lv : ''), W - 18 * ks, 16 * ks, 22 * ks, '#ffffff', 'right');
      if (over.style.display === 'block' && over.textContent) {            // 過關／爆炸的大字
        g.font = 'bold ' + Math.round(64 * ks) + 'px system-ui, sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle';
        g.lineWidth = 8; g.strokeStyle = 'rgba(0,0,0,0.7)'; g.strokeText(over.textContent, W / 2, H * 0.42);
        g.fillStyle = over.style.color || '#fff'; g.fillText(over.textContent, W / 2, H * 0.42);
      }
      var subs = [];                                                       // 字幕：主人的指令、笨笨的回話（各顯示 9 秒）
      if (R0.cmd && now - R0.cmdAt < 9000) subs.push(['🧑 主人：' + R0.cmd, '#ffe08a']);
      if (R0.say && now - R0.sayAt < 9000 && (!R0.cmdAt || R0.sayAt >= R0.cmdAt)) subs.push(['🤖 笨笨：' + R0.say, '#ffffff']);
      if (subs.length) {
        var fs = Math.round(28 * ks), lh = fs * 1.35, rows = [];
        g.font = 'bold ' + fs + 'px system-ui, -apple-system, "PingFang TC", "Noto Sans TC", sans-serif';
        subs.forEach(function (sb) { wrapText(g, sb[0], W * 0.84).forEach(function (ln) { rows.push([ln, sb[1]]); }); });
        var y = H - 22 * ks - rows.length * lh;
        g.fillStyle = 'rgba(0,0,0,0.6)'; g.fillRect(W * 0.06, y - 10 * ks, W * 0.88, rows.length * lh + 18 * ks);
        g.textAlign = 'center'; g.textBaseline = 'top';
        rows.forEach(function (r, i) { g.fillStyle = r[1]; g.fillText(r[0], W / 2, y + i * lh); });
      }
      if (now - R0.badgeAt > 400) {
        R0.badgeAt = now;
        var modeTxt = R0.every > 0 ? ('每 ' + Math.round(R0.every / 1000) + ' 秒自動換機位') : '鎖定機位';
        recBadge.textContent = '● 錄影中 ' + tc + '｜' + modeTxt + '（' + camLabel() + '）';
      }
      if (now - R0.t0 > REC_MAX_MS) stopRec('錄滿 10 分鐘，自動停止');
    }
    var stats = document.createElement('div'); stats.className = 'bd-stats'; stats.style.display = 'none'; host.appendChild(stats);
    function resumeLoop() {
      if (loopRaf && loopWin) { try { loopWin.cancelAnimationFrame(loopRaf); } catch (e) {} loopRaf = 0; }
      lastActive = performance.now();
      loop();
    }
    loop();
    // 除錯用：在瀏覽器 console 可以看場景狀況（root.__bendan3d.info()）
    root.__bendan3d = { scene: scene, camera: camera, setCam: setCam, resumeLoop: resumeLoop,
      catMeme: function () {
        return { seq: actSeq, turn: actTurn, log: actLog.slice(), chars: Object.keys(live), backrooms: !!BRM, hemi: hemi.color.getHexString(),
                 exposure: renderer.toneMappingExposure, brainrotGlb: Object.keys(brainSrc),
                 cats: allCats().map(function (p) { return { act: p.act && p.act.kind, rot: p.pivot.rotation.toArray().slice(0, 3), y: p.pivot.position.y, yaw: p.g.rotation.y,
                                                            legs: p.legs.length, head: !!p.head }; }) };
      },
      playAct: playAct,
      meme: function () { return { id: memeId, shown: memeSpr.visible ? memeSpr.userData.memeId : null, scale: memeSpr.scale.x }; },
      cycleCam: function () { var i = 0; CAMS.forEach(function (c, k) { if (c[0] === cam) i = k; }); setCam(CAMS[(i + 1) % CAMS.length][0]); return cam; },
      setQuality: setQuality, cycleQuality: function () { return setQuality(QCYCLE[(QCYCLE.indexOf(qmode) + 1) % QCYCLE.length]); },
      setAutoCut: setAutoCut, toggleAutoCut: function () { return setAutoCut(!autoCut); },
      toggleRec: function (every) { return REC ? stopRec() : startRec(every); },
      startRec: startRec, stopRec: stopRec, recBlob: function () { return lastRec && lastRec.blob; },
      recState: function () { return REC ? { on: true, seconds: (performance.now() - REC.t0) / 1000, cam: cam, type: REC.type, every: REC.every / 1000 }
                                        : { on: false, last: lastRec && { name: lastRec.name, bytes: lastRec.bytes, type: lastRec.type, seconds: lastRec.seconds } }; },
      setNight: setNight, toggleNight: function () { return setNight(!night); }, isNight: function () { return night; },
      toggleStats: function () { stats.style.display = stats.style.display === 'none' ? 'block' : 'none'; lastActive = performance.now(); return stats.style.display !== 'none'; },
      perf: function () { var i = renderer.info; return { quality: quality, mode: qmode, canvas: [cvs.width, cvs.height], calls: i.render.calls, triangles: i.render.triangles, geometries: i.memory.geometries, textures: i.memory.textures, idle: performance.now() - lastActive > 1500 }; },
      info: function () {
      var n = 0; scene.traverse(function (o) { if (o.isMesh) n++; });
      return { cam: cam, cut: cut, meshes: n, furniture: furnGroups.length, lamps: lamps.length, walls: wallMeshes.length, parts: parts.length,
               robot: robot.position.toArray(), bump: bump.off.toArray(), dmg: dmg, wrecked: wrecked, cats: pets.cat.length, roaches: pets.roach.length, lastFx: lastFx };
    } };
    return { update: update };
  }
