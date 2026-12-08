  // ===== 🌃 主畫面封面（X3 豪華版）：笨笨在暗房間裡發青藍霓虹光、灰塵慢慢飄、鏡頭會呼吸也會跟著滑鼠 =====
  // 這段跟 scene3d.js 一起嵌在遊戲的前端程式裡（widget_mode._js_code），笨笨的模型用 scene3d.js 的 makeBot（跟遊戲裡同一個）。
  // 開關：Python 在主畫面時替 .bd-coverbox 加上 bd-cover-live；看到才建場景，拿掉（進遊戲、結束）就停掉 rAF、釋放 WebGL。
  //       分頁隱藏時只暫停（不釋放），回來接著畫。
  // 退路：畫質「低」、不支援 WebGL、three.js 從 CDN 載不到、系統設定「減少動態效果」→ 不建 3D，畫布保持透明，看到的就是底下的 cover.jpg。
  // 效能：封面跟選單共用主執行緒，畫太重時按鈕要好幾秒才有反應。所以像素比最多 1、每秒最多 30 張，泛光只在畫質「高」才開。
  // 角色插入（cut-in）：滑鼠移到選單按鈕上（或用鍵盤移到按鈕）→ 右邊甩進一塊紅黑面板，笨笨的特寫＋一句台詞（台詞、表情在 widget_mode.CUTIN）。
  //       特寫用同一個 renderer 在面板的「窗」那一塊再畫一次（scissor），不開第二個 WebGL；沒有 3D 時面板裡是 CSS 畫的笨笨。
  // 轉場：按「🎮 遊戲」時在舞台最上層疊一層純視覺的覆蓋層（閃紅、選單碎開、鏡頭俯衝），Python 照常馬上切到遊戲畫面；
  //       覆蓋層自己的 CSS 動畫跑完（animationend／finished）才拿掉，封面的 WebGL 也等那時才釋放；動畫沒開始就馬上拿掉。
  var cover3d = null, coverLoading = null, coverLibs = null, coverGen = 0, coverFailed = false, coverDoc = null, coverQ = null, coverTooSlow = false;
  var COVER_FPS = 30;
  var COVER_LOOK = {                                              // 畫質「自動」用中（太慢就改用靜態封面）；「低」不建 3D
    mid: { dust: 120, bloom: false, shadows: true },
    high: { dust: 260, bloom: true, shadows: true }
  };
  var COVER_BOT_X = 0.55, COVER_FACE_Y = Math.PI - 0.35;          // 笨笨站在畫面右半邊，身體稍微朝左邊的選單
  var COVER_CAM = { x: 0.15, y: 0.95, z: 2.35 };
  var CUT_RES = 0.5;                                              // cut-in 特寫的解析度（相對主畫面；0.7 在軟體算繪的電腦上每張就多 15 ms）
  var COVER_FOV = 38;                                             // 封面鏡頭的視角（度）；俯衝時從這裡往上加
  var COVER_DIVE_MS = 1000;                                       // 鏡頭俯衝的長度（覆蓋層的動畫是 1.2 秒，最後 0.2 秒淡出）

  function coverOnTitle() {             // 主畫面正顯示在舞台上（Notebook 裡只有啟動卡片、舞台沒展開時也不畫）
    var box = q('.bd-coverbox');
    return !!box && box.classList.contains('bd-cover-live') &&
      (root.classList.contains('bendan-popped') || root.classList.contains('bd-inline'));
  }
  function reducedMotion(win) { return !!(win.matchMedia && win.matchMedia('(prefers-reduced-motion: reduce)').matches); }
  function coverBlocked(win) {          // 不能用 3D 封面的原因；可以用就回傳空字串
    if (reducedMotion(win)) return '系統設定了「減少動態效果」';
    if (!win.WebGL2RenderingContext && !win.WebGLRenderingContext) return '瀏覽器不支援 WebGL';
    return '';
  }
  // 幀率上限：用 rAF 的時間戳算離上一張多久，不到一格就跳過（留 2 ms 給 rAF 的抖動，60 Hz 螢幕剛好隔一張畫一張）
  function coverPacer(fps) {
    var step = 1000 / fps, last = -Infinity;
    return function (now) {
      if (now - last < step - 2) return false;
      last = now;
      return true;
    };
  }
  function coverStatic(why) {           // 走退路：什麼都不用做，畫布本來就是透明的；記下來，這次主畫面不再重試
    coverFailed = true;
    console.info('主畫面改用靜態封面圖：' + why);
  }
  // three.js 本體載不到就走退路；泛光（後製）模組載不到只是不開泛光。跟遊戲畫面用同一組網址，瀏覽器只會下載一次。
  function loadCoverLibs() {
    if (!coverLibs) {
      var B = THREE_BASE;
      var post = Promise.all([import(B + '/examples/jsm/postprocessing/EffectComposer.js/+esm'),
        import(B + '/examples/jsm/postprocessing/RenderPass.js/+esm'),
        import(B + '/examples/jsm/postprocessing/UnrealBloomPass.js/+esm'),
        import(B + '/examples/jsm/postprocessing/OutputPass.js/+esm')])
        .catch(function (err) { console.warn('封面的泛光模組載入失敗，封面不開泛光：' + err.message); return null; });
      coverLibs = Promise.all([import(B + '/+esm'), post]).then(function (m) {
        var p = m[1];
        return { THREE: m[0], fx: p && { EffectComposer: p[0].EffectComposer, RenderPass: p[1].RenderPass,
                                          UnrealBloomPass: p[2].UnrealBloomPass, OutputPass: p[3].OutputPass } };
      });
    }
    return coverLibs;
  }
  function startCover() {
    var host = q('.bd-cover-3d'), cover = q('.bd-cover'); if (!host || !cover) return;
    var why = coverQ === 'low' ? '畫質設定為「低」' : coverTooSlow ? '這台電腦畫 3D 封面太慢' : coverBlocked(host.ownerDocument.defaultView || window);
    if (why) { coverStatic(why); return; }
    var gen = ++coverGen;
    coverLoading = loadCoverLibs().then(function (L) {
      if (gen !== coverGen) return;          // 載好之前已經離開主畫面：不要再建
      coverLoading = null;
      if (!host.isConnected) { if (!root.isConnected) unwatchCover(); return; }   // 載好時已經被移出頁面：不要建
      cover3d = makeCover(L, host, cover, COVER_LOOK[coverQ === 'auto' ? 'mid' : coverQ], coverQ === 'auto');
      if (cover3d && cutFaceNow) cover3d.setCutin(cutFaceNow);   // 載好時游標已經停在按鈕上
      syncCover();                           // 套用現在的狀態（例如載入時分頁已經被切走）
    }, function (err) {
      coverLibs = null;                      // 下次回主畫面再試一次
      if (gen !== coverGen) return;
      coverLoading = null;
      coverStatic('three.js 載不到（' + err.message + '）');
    });
  }
  function stopCover() {
    coverGen++; coverLoading = null;
    if (cover3d) { cover3d.dispose(); cover3d = null; }
  }
  function unwatchCover() {             // 整個遊戲被移出頁面（例如重新執行 Notebook 那格）：不再看 class、不再聽分頁隱藏
    coverObserver.disconnect();
    if (coverDoc) { coverDoc.removeEventListener('visibilitychange', syncCover); coverDoc = null; }
  }
  function syncCover() {
    if (coverGo && !coverGo.isConnected) { coverGoFinish(coverGo); return; }   // 覆蓋層沒等到動畫結束就被移出頁面：收尾（收尾會再叫一次這裡）
    var doc = root.ownerDocument;
    if (doc !== coverDoc) {                  // 開成獨立視窗或拉回 Notebook：改聽新視窗的分頁隱藏事件，並重啟 rAF
      if (coverDoc) coverDoc.removeEventListener('visibilitychange', syncCover);
      doc.addEventListener('visibilitychange', syncCover); coverDoc = doc;
      if (cover3d) { cover3d.setPaused(true); cover3d.setPaused(false); }
    }
    var qk = savedQuality();
    if (qk !== coverQ) {                     // 在設定面板換了畫質（面板按鈕的 class 會變，這裡就會被叫到）：照新畫質重建
      coverQ = qk; coverFailed = false; coverTooSlow = false;
      if (cover3d || coverLoading) stopCover();
    }
    if (!coverOnTitle()) {
      cutHover = cutFocus = null;                            // 離開主畫面時游標、焦點的狀態收不到離開事件：直接清掉
      cutinSync();
      if (coverGo && cover3d) { cover3d.setPaused(doc.visibilityState === 'hidden'); return; }   // 轉場還在俯衝：等覆蓋層的動畫跑完才釋放
      coverFailed = false; if (cover3d || coverLoading) stopCover(); return;
    }
    cutinSync();                             // 設定、測試面板開關時（按鈕的 class 變了）重新決定要不要插入
    if (!cover3d) { if (!coverLoading && !coverFailed) startCover(); return; }
    cover3d.setPaused(doc.visibilityState === 'hidden');
  }

  // ---- 角色插入（cut-in）：哪顆按鈕被指到（滑鼠）或被選到（鍵盤）就換哪一句台詞、哪個表情 ----
  var cutHover = null, cutFocus = null, cutShown = null, cutFaceNow = null, coverGo = null;
  function cutKey(el) {                 // 選單按鈕 → play／test／settings／quit（Python 替每顆按鈕加的 class：bd-cut-*）
    var pill = el && el.closest ? el.closest('.bd-pill') : null;
    var m = pill && /(?:^|\s)bd-cut-(\w+)/.exec(pill.className);
    return m ? m[1] : null;
  }
  function cutinSync() {                // 設定、測試面板開著時不插入（面板就疊在同一個位置）
    var cut = q('.bd-cutin'); if (!cut) return;
    var who = q('.bd-pill.mod-active') ? null : (cutHover || cutFocus);
    if (who === cutShown) return;
    cutShown = who;
    var lines = cut.querySelectorAll('.bd-cutin-line'), face = null;
    for (var i = 0; i < lines.length; i++) {
      var on = lines[i].getAttribute('data-who') === who;
      lines[i].classList.toggle('on', on);
      if (on) face = lines[i].getAttribute('data-face');
    }
    cutFaceNow = face;
    if (face) cut.setAttribute('data-face', face);         // 沒有 3D 時 CSS 畫的笨笨也換表情
    cut.classList.toggle('on', !!face);
    if (cover3d) cover3d.setCutin(face);
  }
  root.addEventListener('pointerover', function (e) {
    var k = cutKey(e.target); if (k !== cutHover) { cutHover = k; cutinSync(); }
  });
  root.addEventListener('pointerleave', function () { if (cutHover) { cutHover = null; cutinSync(); } });
  root.addEventListener('focusin', function (e) {          // 只認鍵盤移過來的焦點：滑鼠按完按鈕也會留著焦點，不然面板收不回去
    var k = e.target.matches && e.target.matches(':focus-visible') ? cutKey(e.target) : null;
    if (k !== cutFocus) { cutFocus = k; cutinSync(); }
  });
  root.addEventListener('focusout', function () { if (cutFocus) { cutFocus = null; cutinSync(); } });   // 移到下一顆按鈕時 focusin 會再設回來

  // ---- 按「🎮 遊戲」的轉場：只是畫面效果，點擊照常送給 Python（ipywidgets 在按鈕上的處理先跑，這裡是冒泡到 root 才看到） ----
  function coverGoStart() {
    if (coverGo && !coverGo.isConnected) coverGoFinish(coverGo);   // 上一層沒收到動畫事件就被移出頁面：先清掉，不然再也不播
    var stage = q('.bendan-stage'); if (coverGo || !stage) return;
    var doc = root.ownerDocument, win = doc.defaultView || window;
    if (reducedMotion(win)) return;                          // 減少動態效果：不播（cut-in 只剩台詞淡入淡出，見 GAME_CSS）
    var go = doc.createElement('div'); go.className = 'bd-go';
    ['bd-go-bg', 'bd-go-cam', 'bd-go-slash', 'bd-go-flash'].forEach(function (c) {
      var d = doc.createElement('div'); d.className = c; go.appendChild(d);
    });
    // 選單碎開：每顆按鈕複製兩半（斜切），各自往不同方向甩出去；位置用按鈕沒變形前的中心（斜切不會移動中心）
    var sr = stage.getBoundingClientRect(), pills = root.querySelectorAll('.bd-menucol .bd-pill');
    for (var i = 0; i < pills.length; i++) {
      var r = pills[i].getBoundingClientRect(), w = pills[i].offsetWidth, h = pills[i].offsetHeight;
      for (var half = 0; half < 2; half++) {
        var s = pills[i].cloneNode(true);
        s.classList.add('bd-go-shard', half ? 'bd-go-shard-b' : 'bd-go-shard-a');
        s.removeAttribute('id'); s.setAttribute('tabindex', '-1'); s.setAttribute('aria-hidden', 'true');
        s.style.setProperty('left', (r.left + r.width / 2 - sr.left - w / 2) + 'px', 'important');
        s.style.setProperty('top', (r.top + r.height / 2 - sr.top - h / 2) + 'px', 'important');
        s.style.setProperty('width', w + 'px', 'important'); s.style.setProperty('height', h + 'px', 'important');
        s.style.setProperty('--i', String(i));
        go.appendChild(s);
      }
    }
    go.addEventListener('animationend', coverGoEnd); go.addEventListener('animationcancel', coverGoEnd);
    stage.appendChild(go); coverGo = go;
    // 動畫根本沒開始（祖先 display:none、使用者關掉動畫）時兩個事件都不會來：沒有動畫就馬上收尾；
    // 有的話 finished 也當收尾訊號（跑完 resolve、被取消 reject），和事件誰先到都一樣，收尾只做一次
    var anims = go.getAnimations();
    if (!anims.length) { coverGoFinish(go); return; }
    function done() { coverGoFinish(go); }
    Promise.all(anims.map(function (a) { return a.finished; })).then(done, done);
    // 保底逾時：避免在獨立視窗或瀏覽器節流時動畫事件沒送到導致覆蓋層卡死
    win.setTimeout(done, 1500);
    if (cover3d) cover3d.dive(go.querySelector('.bd-go-cam'));
  }
  function coverGoEnd(e) {
    if (e.target !== coverGo) return;    // 碎片、閃光這些子元素的動畫結束也會冒泡上來：只認覆蓋層自己的
    coverGoFinish(coverGo);
  }
  function coverGoFinish(go) {          // 冪等：只收現在這一層；已經收過、或是舊覆蓋層遲到的訊號都不做事
    if (go !== coverGo) return;
    coverGo = null;
    if (cover3d) cover3d.dive(null);     // 畫布放回封面：還在主畫面（例如關卡沒解鎖）就接著畫，已經進遊戲就由 syncCover 釋放
    go.remove();
    syncCover();
  }
  root.addEventListener('click', function (e) { if (cutKey(e.target) === 'play') coverGoStart(); });

  function makeCover(L, host, cover, look, auto) {
    var THREE = L.THREE, doc = host.ownerDocument;
    var renderer;
    try { renderer = new THREE.WebGLRenderer({ canvas: doc.createElement('canvas'), antialias: true, powerPreference: 'low-power' }); }
    catch (err) { coverStatic('建不起 WebGL 畫布（' + err.message + '）'); return null; }   // three.js 拿不到 WebGL 環境時會丟錯
    var shadows = look.shadows;
    renderer.shadowMap.enabled = shadows; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.1;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.shadowMap.autoUpdate = false;                   // 陰影每張只算一次（cut-in 的特寫是同一張裡的另一次 render）
    var cvs = renderer.domElement; host.appendChild(cvs);
    function onLost() { stopCover(); coverStatic('WebGL 畫布遺失'); }
    cvs.addEventListener('webglcontextlost', onLost);

    var BG = '#04070d', scene = new THREE.Scene();
    scene.background = new THREE.Color(BG); scene.fog = new THREE.FogExp2(BG, 0.2);
    var camera = new THREE.PerspectiveCamera(COVER_FOV, 16 / 9, 0.05, 60);
    var cutCam = new THREE.PerspectiveCamera(32, 1, 0.05, 30), cutBg = new THREE.Color('#e60012'), sceneBg = scene.background;
    var K = bot3dKit(THREE);
    // 地板：深色磁磚＋青藍霓虹格線（一格 50 公分，跟遊戲一樣；格線是自發光貼圖，開泛光時會亮起來）
    var grid = K.canvasTex(function (g, S) {
      g.fillStyle = '#000'; g.fillRect(0, 0, S, S);
      g.strokeStyle = '#ffffff'; g.lineWidth = 2; g.strokeRect(1, 1, S - 2, S - 2);
    }, 128, 80);
    var floor = new THREE.Mesh(new THREE.PlaneGeometry(40, 40), new THREE.MeshStandardMaterial({
      color: '#0a1018', roughness: 0.32, metalness: 0.55, emissive: '#22d3ee', emissiveMap: grid, emissiveIntensity: 0.8 }));
    floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; scene.add(floor);
    var wall = new THREE.Mesh(new THREE.PlaneGeometry(40, 8), new THREE.MeshStandardMaterial({ color: '#070b12', roughness: 0.9 }));
    wall.position.set(0, 4, -3.5); wall.receiveShadow = true; scene.add(wall);
    function neon(w, h, x, y, color, k) {    // 牆上的自發光燈條（亮度乘上 k 超過 1，泛光才抓得到）
      var m = new THREE.Mesh(new THREE.BoxGeometry(w, h, 0.03), new THREE.MeshBasicMaterial({ color: new THREE.Color(color).multiplyScalar(k), toneMapped: false }));
      m.position.set(x, y, -3.48); scene.add(m);
    }
    neon(9, 0.04, 1.2, 1.6, '#22e5ff', 3); neon(9, 0.02, 1.2, 1.48, '#22e5ff', 2);
    neon(0.04, 3, 3.2, 1.5, '#22e5ff', 2.5); neon(0.04, 3, -1.9, 1.5, '#22e5ff', 1.6);
    neon(2.4, 0.04, -2.9, 0.55, '#ff1f3d', 2.5);                    // 一條紅色燈條，跟左邊的紅黑選單撞色

    var hemi = new THREE.HemisphereLight(0x3a6b8a, 0x05070b, 0.7); scene.add(hemi);
    var key = new THREE.SpotLight(0x5eeaff, 7, 12, 0.5, 0.6, 1.5);
    key.position.set(COVER_BOT_X + 1.6, 3.4, 2); key.target.position.set(COVER_BOT_X, 0, 0);
    key.castShadow = shadows; key.shadow.mapSize.set(1024, 1024); key.shadow.bias = -0.0004; key.shadow.normalBias = 0.02;
    scene.add(key, key.target);
    var rim = new THREE.PointLight(0xff2a45, 5, 6, 2); rim.position.set(COVER_BOT_X - 1.3, 0.6, -1.2); scene.add(rim);

    // 笨笨：跟遊戲同一個模型，開心的臉
    var RB = makeBot(THREE, K, shadows), robot = RB.robot;
    robot.position.set(COVER_BOT_X, 0, 0); scene.add(robot);
    RB.drawFace('happy');
    RB.floorGlowMat.opacity = 0.5;
    // cut-in 的特寫只畫笨笨（和照它的燈），背景是一片紅：Persona 的角色插入就是這樣，而且只多畫笨笨那幾個像素
    robot.traverse(function (o) { o.layers.enable(1); });
    [hemi, key, rim].forEach(function (l) { l.layers.enable(1); });
    cutCam.layers.set(1);

    // 灰塵：在光裡慢慢往上飄、左右晃，飄出房間就從地板重來
    var N = look.dust, dpos = new Float32Array(N * 3), drise = new Float32Array(N);
    for (var i = 0; i < N; i++) {
      dpos[i * 3] = (Math.random() - 0.5) * 7; dpos[i * 3 + 1] = Math.random() * 2.6; dpos[i * 3 + 2] = -3.2 + Math.random() * 5.2;
      drise[i] = 0.02 + Math.random() * 0.06;
    }
    var dgeo = new THREE.BufferGeometry(); dgeo.setAttribute('position', new THREE.BufferAttribute(dpos, 3));
    var mote = K.canvasTex(function (g, S) {
      var gr = g.createRadialGradient(S / 2, S / 2, 0, S / 2, S / 2, S / 2);
      gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(0.35, 'rgba(170,240,255,.5)'); gr.addColorStop(1, 'rgba(170,240,255,0)');
      g.fillStyle = gr; g.fillRect(0, 0, S, S);
    }, 32);
    scene.add(new THREE.Points(dgeo, new THREE.PointsMaterial({ map: mote, size: 0.03, color: '#bff6ff', transparent: true, opacity: 0.85,
                                                                 depthWrite: false, blending: THREE.AdditiveBlending })));

    // 泛光：只有畫質「高」才開；需要 WebGL2 和半浮點畫布（跟遊戲的後製一樣的條件）
    var fx = null, caps = renderer.capabilities, ext = renderer.extensions;
    if (L.fx && look.bloom && caps.isWebGL2 && (ext.has('EXT_color_buffer_half_float') || ext.has('EXT_color_buffer_float'))) {
      fx = new L.fx.EffectComposer(renderer, new THREE.WebGLRenderTarget(2, 2, { type: THREE.HalfFloatType, samples: Math.min(4, caps.maxSamples || 0) }));
      fx.addPass(new L.fx.RenderPass(scene, camera));
      fx.addPass(new L.fx.UnrealBloomPass(new THREE.Vector2(2, 2), 0.7, 0.45, 1.0));
      fx.addPass(new L.fx.OutputPass());
      RB.glowMat.color.multiplyScalar(3);
    }
    function freeBloom() {
      if (!fx) return;
      fx.passes.forEach(function (p) { if (p.dispose) p.dispose(); }); fx.dispose(); fx = null;
      RB.glowMat.color.multiplyScalar(1 / 3);
    }
    function dropBloom(why) { if (fx) { freeBloom(); console.info('封面關掉泛光：' + why); } }

    // 滑鼠：游標在舞台上移動 → 鏡頭小幅平移、傾斜，笨笨微微轉向游標；觸控不跟
    var stage = cover.closest('.bd-titlescreen') || cover, aim = { x: 0, y: 0 }, look = { x: 0, y: 0 };
    function onMove(e) {
      if (e.pointerType !== 'mouse') return;
      var r = stage.getBoundingClientRect(); if (!r.width || !r.height) return;
      aim.x = Math.max(-1, Math.min(1, (e.clientX - r.left) / r.width * 2 - 1));
      aim.y = Math.max(-1, Math.min(1, (e.clientY - r.top) / r.height * 2 - 1));
    }
    function onLeave() { aim.x = 0; aim.y = 0; }
    stage.addEventListener('pointermove', onMove); stage.addEventListener('pointerleave', onLeave);

    var clock = new THREE.Clock(), pace = coverPacer(COVER_FPS), raf = 0, rafWin = null, paused = false, shown = false, T = 0, w0 = 0, h0 = 0;
    var sampled = 0, slowFrames = 0, center = new THREE.Vector3(), fwd = new THREE.Vector3(), aimAt = new THREE.Vector3();
    var shot = cover.querySelector('.bd-cutin-shot'), cutEl = cover.querySelector('.bd-cutin'), cutFace = null, hop = 0;
    var dive = null;                                         // 轉場中：{ t0: 開始的 rAF 時間戳 }
    function fit() {
      var W = host.clientWidth, H = host.clientHeight;
      if (!W || !H || (W === w0 && H === h0)) return;
      w0 = W; h0 = H;
      var win = host.ownerDocument.defaultView || window;
      var pr = Math.min(1, win.devicePixelRatio || 1, FS_MAX_BUFFER_W / W);
      renderer.setPixelRatio(pr); renderer.setSize(W, H, false);
      if (fx) { fx.setPixelRatio(pr); fx.setSize(W, H); }
      camera.aspect = W / H; camera.updateProjectionMatrix();
    }
    function frame(now) {
      // 被移出頁面時 MutationObserver 收不到事件：自己發現就完整釋放 WebGL，遊戲本體也不在了就連監聽一起解除。
      // Python 改封面的 class 時 ipywidgets 會重畫整段 HTML（舊的 host 就不在頁面上了）：轉場俯衝中畫布在覆蓋層裡，畫完才釋放
      if (!host.isConnected && !(dive && cvs.isConnected)) { stopCover(); if (!root.isConnected) unwatchCover(); return; }
      var win = host.ownerDocument.defaultView || window;    // 開成獨立視窗後要用新視窗的 rAF
      rafWin = win; raf = win.requestAnimationFrame(frame);
      if (now === undefined) now = win.performance.now();
      if (!pace(now)) return;
      var raw = clock.getDelta(), dt = Math.min(raw, 0.05); T += dt;
      fit();
      var k = 1 - Math.exp(-dt * 3);                           // 跟游標的平滑程度（跟幀率無關）
      look.x += (aim.x - look.x) * k; look.y += (aim.y - look.y) * k;
      // 鏡頭：很慢地前後推（呼吸感）＋跟著游標小幅平移、傾斜
      camera.position.set(COVER_CAM.x + look.x * 0.35, COVER_CAM.y + Math.sin(T * 0.45) * 0.03 - look.y * 0.15,
                          COVER_CAM.z - Math.sin(T * 0.32) * 0.18);
      center.set(COVER_BOT_X - 0.3 + look.x * 0.12, 0.14 - look.y * 0.05, 0);
      // 笨笨：身體微微轉向游標（右邊的游標 → 轉向畫面右邊），雷達、邊刷慢慢轉，燈環和狀態燈呼吸；cut-in 開始時跳一下
      robot.rotation.y = COVER_FACE_Y + look.x * 0.45 + Math.sin(T * 0.4) * 0.05;
      fwd.set(-Math.sin(robot.rotation.y), 0, -Math.cos(robot.rotation.y));     // 笨笨的正前方（模型的 −z）
      hop = Math.max(0, hop - dt * 3); robot.position.y = 0.06 * Math.sin(hop * Math.PI) * hop;
      var e = 0;                                               // 轉場俯衝的進度（0～1，頭尾放慢）
      if (dive) {                                              // 轉場：鏡頭從現在的位置俯衝到笨笨頭頂前面，邊衝邊歪
        if (dive.t0 === null) dive.t0 = now;
        var u = Math.min(1, (now - dive.t0) / COVER_DIVE_MS); e = u * u * (3 - 2 * u);
        aimAt.copy(robot.position).addScaledVector(fwd, 0.42).setY(0.42);
        camera.position.lerp(aimAt, e);
        center.lerp(aimAt.copy(robot.position).setY(0.12), e);
        camera.fov = COVER_FOV + 24 * e * e; camera.updateProjectionMatrix();
      }
      camera.lookAt(center); camera.rotateZ(-look.x * 0.035 * (1 - e) + 0.25 * e);
      RB.lidar.rotation.y += dt * 2;
      RB.brushes.forEach(function (b, j) { b.rotation.y += (j ? -1 : 1) * dt * 3; });
      var pulse = 0.5 + 0.5 * Math.sin(T * 1.6);
      RB.ringMat.emissiveIntensity = (fx ? 3 : 1.6) * (0.75 + 0.25 * pulse);
      RB.ledMat.emissiveIntensity = 0.4 + 2.2 * pulse;
      RB.glowMat.opacity = 0.6 + 0.35 * pulse;
      var p = dgeo.attributes.position.array;
      for (var n = 0; n < N; n++) {
        p[n * 3 + 1] += drise[n] * dt; p[n * 3] += Math.sin(T * 0.3 + n) * 0.04 * dt;
        if (p[n * 3 + 1] > 2.6) p[n * 3 + 1] = 0;
      }
      dgeo.attributes.position.needsUpdate = true;
      renderer.shadowMap.needsUpdate = true;
      if (fx) fx.render(dt); else renderer.render(scene, camera);
      if (cutFace && !dive) drawCutin();
      if (!shown) { shown = true; cover.classList.add('bd-cover-3d-on'); if (cutEl) cutEl.classList.add('bd-cutin-3d'); }
      // 效能：量第 6～25 張，超過一半慢於每秒 24 張（上限是 30 張）→ 開著泛光就關掉泛光；畫質「自動」就改用靜態封面
      if ((fx || auto) && sampled < 25) {
        sampled++;
        if (sampled > 5 && raw > 1 / 24) slowFrames++;
        if (sampled === 25 && slowFrames > 10) {
          if (fx) dropBloom('畫面太慢（每秒不到 24 張）');
          else { coverTooSlow = true; stopCover(); coverStatic('畫面太慢（每秒不到 24 張）'); }
        }
      }
    }
    // cut-in 的特寫：先用較低解析度畫進小貼圖（只畫笨笨，背景一片紅），再貼到面板的「窗」（.bd-cutin-shot）那一塊（scissor）。
    // 同一個 renderer、同一個 WebGL；縮小解析度（CUT_RES）是因為軟體算繪的電腦上，全解析度特寫會讓每張多花三成時間。
    // 小貼圖裡是線性色彩、沒做色調對應；貼上畫布時（MeshBasicMaterial 預設 toneMapped）才跟主畫面一樣做 ACES 和 sRGB
    var cutRT = new THREE.WebGLRenderTarget(2, 2), cutView = new THREE.Scene(), cutOrtho = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    var cutQuad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.MeshBasicMaterial({ map: cutRT.texture, depthTest: false, depthWrite: false }));
    cutView.add(cutQuad);
    function drawCutin() {
      var s = shot.getBoundingClientRect(), c = cvs.getBoundingClientRect();
      if (!s.width || !s.height || !c.width) return;
      var k = w0 / c.width, x = (s.left - c.left) * k, y = (c.bottom - s.bottom) * k, w = s.width * k, h = s.height * k;
      var pr = renderer.getPixelRatio() * CUT_RES, rw = Math.max(1, Math.round(w * pr)), rh = Math.max(1, Math.round(h * pr));
      if (cutRT.width !== rw || cutRT.height !== rh) cutRT.setSize(rw, rh);
      cutCam.position.copy(robot.position).addScaledVector(fwd, 0.72).setY(0.66);
      cutCam.position.x += Math.sin(T * 0.7) * 0.03;
      cutCam.aspect = w / h; cutCam.updateProjectionMatrix();
      cutCam.lookAt(aimAt.copy(robot.position).addScaledVector(fwd, -0.06).setY(0.06));
      scene.background = cutBg; renderer.setRenderTarget(cutRT); renderer.render(scene, cutCam); renderer.setRenderTarget(null); scene.background = sceneBg;
      renderer.setViewport(x, y, w, h); renderer.setScissor(x, y, w, h); renderer.setScissorTest(true);
      renderer.render(cutView, cutOrtho);
      renderer.setScissorTest(false); renderer.setViewport(0, 0, w0, h0);
    }
    function setCutin(face) {
      if (face && face !== cutFace) hop = 1;
      cutFace = face; RB.drawFace(face || 'happy');
    }
    function setDive(layer) {            // layer：把畫布搬進轉場覆蓋層開始俯衝；null：搬回封面、鏡頭回原位
      if (layer) { layer.appendChild(cvs); dive = { t0: null }; RB.drawFace('cool'); return; }
      dive = null; host.appendChild(cvs); camera.fov = COVER_FOV; camera.updateProjectionMatrix(); RB.drawFace(cutFace || 'happy');
    }
    function setPaused(on) {
      if (on === paused) return;
      paused = on;
      if (on) { rafWin.cancelAnimationFrame(raf); raf = 0; }
      else { clock.getDelta(); frame(); }                    // 丟掉暫停的那段時間，動畫不會跳一大格
    }
    function dispose() {
      if (raf) rafWin.cancelAnimationFrame(raf);
      raf = 0;
      stage.removeEventListener('pointermove', onMove); stage.removeEventListener('pointerleave', onLeave);
      cvs.removeEventListener('webglcontextlost', onLost);
      freeBloom();
      cutRT.dispose(); cutQuad.geometry.dispose(); cutQuad.material.dispose();
      scene.traverse(function (o) {
        if (o.geometry) o.geometry.dispose();
        if (o.material) (Array.isArray(o.material) ? o.material : [o.material]).forEach(function (m) {
          if (m.map) m.map.dispose(); if (m.emissiveMap) m.emissiveMap.dispose(); m.dispose();
        });
      });
      renderer.dispose(); renderer.forceContextLoss();
      cvs.remove(); cover.classList.remove('bd-cover-3d-on');
      if (cutEl) cutEl.classList.remove('bd-cutin-3d');
    }
    frame();
    return { setPaused: setPaused, dispose: dispose, setCutin: setCutin, dive: setDive };
  }

  var coverObserver = new MutationObserver(syncCover);
  coverObserver.observe(root, { subtree: true, childList: true, attributes: true, attributeFilter: ['class'] });
  syncCover();
