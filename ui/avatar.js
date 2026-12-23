/* Анимированный аватар: реактор с кольцами, лица (:) :3 ^_^ …) и точечные сферы в духе thinking-orbs.
   Реагирует на состояние и уровень звука. */
class Avatar {
  constructor(canvas, opts = {}) {
    this.mini = !!opts.mini; this.dead = false; this.paused = false;
    this.c = canvas; this.g = canvas.getContext('2d');
    this.state = 'idle'; this.level = 0; this.target = 0; this.t = 0; this.rot = 0;
    this.style = 'jarvis'; this.ripples = []; this.lastRipple = 0; this.glitch = 0;
    this.col = { a: [77, 225, 255], b: [27, 139, 255] };
    this.reduce = false;
    this.parts = Array.from({ length: 90 }, () => ({
      a: Math.random() * 6.283, r: 0.86 + Math.random() * 0.26, s: (Math.random() - .5) * .25, z: .6 + Math.random() * 1.6, p: Math.random() * 6.283
    }));
    // точки сферы (спираль Фибоначчи) — движок точечных «думающих шаров»
    const N = this.mini ? 80 : 280;
    this.dots = Array.from({ length: N }, (_, i) => {
      const y = 1 - 2 * (i + .5) / N, rr = Math.sqrt(1 - y * y), th = i * 2.399963229728653;
      return { x: Math.cos(th) * rr, y, z: Math.sin(th) * rr, lat: Math.asin(y) };
    });
    this.buf = []; this.dt = .016;
    this.face = 'smile'; this.faceRes = 'smile'; this.emotion = 'neutral';
    if (this.mini) this.t = Math.random() * 8;
    this.gx = 0; this.gy = 0; this.mo = 0; this.blinkP = -1; this.blinkWait = 2.5;
    this.onResize = () => this.resize();
    this.observer=new ResizeObserver(this.onResize);
    this.observer.observe(canvas);
    this.resize(); addEventListener('resize', this.onResize);
    this.last = performance.now();
    this.visibility = () => this.schedule();
    document.addEventListener('visibilitychange',this.visibility);
    this.inView = true;
    this.view = new IntersectionObserver(([entry])=>{
      this.inView = entry.isIntersecting;
      this.schedule();
    });
    this.view.observe(canvas);
    this.schedule();
  }
  setColors(a, b) { this.col = { a, b }; }
  setAnimated(on) { this.reduce = !on; }
  setStyle(s) { this.style = s; }
  setState(s) { this.state = s; }
  setPaused(v) { this.paused = !!v; this.schedule(); }
  schedule() {
    if(this.raf) cancelAnimationFrame(this.raf);
    this.raf = 0;
    if(!this.dead && !this.paused && !document.hidden && this.inView)
      this.raf = requestAnimationFrame(t=>{this.raf=0;this.frame(t)});
  }
  // лицо: конкретное или 'auto' — тогда по эмоции (setEmotion)
  setFace(k) { this.face = k || 'auto'; this.faceRes = this.face === 'auto' ? (Avatar.EMO[this.emotion] || 'smile') : this.face; }
  setEmotion(e) {
    if (!Avatar.EMO[e]) e = 'neutral';
    if (e === this.emotion) return;
    this.emotion = e;
    if (this.face === 'auto') { this.faceRes = Avatar.EMO[e]; this.blinkP = 0; }   // смена выражения — через моргание
  }
  destroy() { this.dead = true; this.schedule(); clearInterval(this.emotionTimer);
    document.removeEventListener('visibilitychange',this.visibility); this.view.disconnect(); this.observer.disconnect(); removeEventListener('resize', this.onResize); }
  setLevel(v) { this.target = Math.max(0, Math.min(1.3, v)); }
  resize() {
    const d = devicePixelRatio || 1, r = this.c.getBoundingClientRect();
    this.w = r.width; this.h = r.height;
    this.c.width = Math.max(1, r.width * d); this.c.height = Math.max(1, r.height * d);
    this.g.setTransform(d, 0, 0, d, 0, 0);
  }
  rgba(c, a) { return `rgba(${c[0]},${c[1]},${c[2]},${a})`; }
  // радиус правильного n-угольника в направлении th (n=0 — круг)
  rad(r, th, n) {
    if (!n) return r;
    const k = Math.PI * 2 / n, m = ((th % k) + k) % k;
    return r * Math.cos(Math.PI / n) / Math.cos(m - k / 2);
  }
  path(cx, cy, r, a0, a1, n) {
    const g = this.g; g.beginPath();
    for (let th = a0, i = 0; th <= a1 + 1e-6; th += 0.04, i++) {
      const rr = this.rad(r, th, n), x = cx + Math.cos(th) * rr, y = cy + Math.sin(th) * rr;
      i ? g.lineTo(x, y) : g.moveTo(x, y);
    }
  }
  // ---------- сферы и лица ----------
  drawOrbFace(g, w, h, cx, cy, R, st, L, A, B) {
    const t = this.t, dt = this.dt, style = this.style, withFace = style !== 'sphere';
    g.clearRect(0, 0, w, h);
    // свечение
    const gr = g.createRadialGradient(cx, cy, 0, cx, cy, R * 1.3);
    gr.addColorStop(0, this.rgba(A, .14 + .26 * L)); gr.addColorStop(.6, this.rgba(B, .05 + .07 * L)); gr.addColorStop(1, this.rgba(B, 0));
    g.fillStyle = gr; g.fillRect(0, 0, w, h);
    if (style === 'face') { if (!this.mini) this.drawDotRing(g, cx, cy, R, st, L, A, B); }
    else this.drawOrb(g, cx, cy, R * .94, st, L, A, B, withFace);
    if (withFace) this.drawFace(g, cx, cy, R, st, L, A, B);
    else {   // ядро в центре сферы
      const cr = R * .09 * (1 + .5 * L), c2 = g.createRadialGradient(cx, cy, 0, cx, cy, cr * 3);
      c2.addColorStop(0, 'rgba(255,255,255,.9)'); c2.addColorStop(.3, this.rgba(A, .8)); c2.addColorStop(1, this.rgba(B, 0));
      g.fillStyle = c2; g.beginPath(); g.arc(cx, cy, cr * 3, 0, 6.283); g.fill();
    }
  }
  // точечный шар: Фибоначчи-сфера, состояния — покой / слушаю (волна по кольцам) / думаю (сканер-меридиан) / говорю (волнистые полосы)
  drawOrb(g, cx, cy, Rs, st, L, A, B, withFace) {
    const t = this.t, TAU = 6.283185307179586;
    // Use the same continuous rotation for every state and avatar.
    const cyw = Math.cos(this.rot), syw = Math.sin(this.rot);
    const tilt = withFace ? .16 : .42 + .08 * Math.sin(t * .3), ct = Math.cos(tilt), stt = Math.sin(tilt);
    const scan = t * 3.2, buf = this.buf; buf.length = 0;
    const breathe = st === 'idle' ? 1 + .022 * Math.sin(t * 1.3) : 1;
    for (const d of this.dots) {
      const xr = d.x * cyw + d.z * syw, zr = -d.x * syw + d.z * cyw;
      const y2 = d.y * ct - zr * stt, z2 = d.y * stt + zr * ct;
      let rr = breathe, near = 0;
      if (st === 'listening') rr += (.03 + .15 * L) * Math.sin(d.lat * 9 - t * 6);
      else if (st === 'thinking') {
        rr += .02 * Math.sin(t * 3 + d.lat * 4);
        let df = (Math.atan2(zr, xr) - scan) % TAU; if (df > Math.PI) df -= TAU; if (df < -Math.PI) df += TAU;
        near = Math.max(0, 1 - Math.abs(df) / .42);
      } else if (st === 'speaking') rr += (.03 + .12 * L) * Math.sin(d.lat * 5 + t * 4 + Math.atan2(zr, xr) * 2);
      const depth = (z2 + 1) / 2, p = Rs * rr;
      let a = .10 + .72 * depth + near * .6;
      const sx = cx + xr * p, sy = cy + y2 * p;
      if (withFace && z2 > 0) {                   // перед лицом точки приглушаем, чтобы лицо читалось
        const dist = Math.hypot(sx - cx, sy - cy) / Rs;
        a *= .14 + .86 * Math.min(1, Math.max(0, (dist - .5) / .25));
      }
      buf.push([sx, sy, z2, Math.min(1, a), Rs * .0165 * (this.mini ? 1.7 : 1) * (.55 + .95 * depth) * (1 + near * .9)]);
    }
    // точки группируются по стороне и прозрачности: ~16 заливок на кадр вместо сотен
    const Q = 8, bk = this._bk || (this._bk = Array.from({ length: 2 * Q }, () => []));
    for (const b of bk) b.length = 0;
    for (const q of buf) bk[(q[2] > 0 ? Q : 0) + Math.min(Q - 1, (q[3] * Q) | 0)].push(q);
    for (let i = 0; i < 2 * Q; i++) {
      const arr = bk[i]; if (!arr.length) continue;
      g.fillStyle = this.rgba(i >= Q ? A : B, ((i % Q) + .5) / Q);
      g.beginPath();
      for (const q of arr) { const r = Math.max(.6, q[4]); g.moveTo(q[0] + r, q[1]); g.arc(q[0], q[1], r, 0, TAU); }
      g.fill();
    }
  }
  // тонкое точечное кольцо вокруг плоского лица
  drawDotRing(g, cx, cy, R, st, L, A, B) {
    const n = 64, t = this.t, TAU = 6.283185307179586;
    for (let i = 0; i < n; i++) {
      const th = i / n * TAU - Math.PI / 2;
      let k = 0;
      if (st === 'thinking') { let d = ((th - t * 3.2) % TAU + TAU) % TAU; k = Math.max(0, 1 - Math.min(d, TAU - d) / .9); }
      else if (st === 'listening' || st === 'speaking') k = L * (.5 + .5 * Math.sin(th * 6 + t * 5));
      else k = .12 * (1 + Math.sin(t * 1.2 + th * 2));
      const rr = R * (.93 + .04 * k), r = R * .011 * (1 + k * 1.6);
      g.fillStyle = this.rgba(i % 2 ? B : A, .28 + .6 * Math.min(1, k));
      g.beginPath(); g.arc(cx + Math.cos(th) * rr, cy + Math.sin(th) * rr, r, 0, TAU); g.fill();
    }
  }
  rrect(g, x, y, w, h, r) {
    g.beginPath();
    if (g.roundRect) g.roundRect(x, y, w, h, r);
    else g.rect(x, y, w, h);
  }
  drawFace(g, cx, cy, R, st, L, A, B) {
    const t = this.t, dt = this.dt, kind = this.faceRes, TAU = 6.283185307179586;
    // моргание
    if (this.blinkP < 0) { this.blinkWait -= dt; if (this.blinkWait <= 0 && !this.reduce) this.blinkP = 0; }
    else { this.blinkP += dt / .16; if (this.blinkP >= 1) { this.blinkP = -1; this.blinkWait = 2 + Math.random() * 4; } }
    const blink = this.blinkP < 0 ? 1 : Math.max(.08, 1 - Math.sin(this.blinkP * Math.PI));
    // взгляд
    let gx, gy;
    if (st === 'thinking') { gx = Math.sin(t * 1.4) * .6; gy = -.5; }
    else if (st === 'listening') { gx = 0; gy = 0; }
    else { gx = Math.sin(t * .37) * .3 + Math.sin(t * .93) * .12; gy = Math.sin(t * .29) * .15; }
    const k = Math.min(1, dt * 6); this.gx += (gx - this.gx) * k; this.gy += (gy - this.gy) * k;
    // рот: открывается от громкости речи
    let mo = 0;
    if (st === 'speaking') mo = Math.min(1, Math.max(L * 1.15, .16 + .18 * Math.abs(Math.sin(t * 8.3) * Math.sin(t * 3.1 + 1))));
    this.mo += (mo - this.mo) * .45; mo = this.mo;
    const s = R * (this.mini ? .68 : .56), es = st === 'listening' ? 1.14 : st === 'thinking' ? .82 : 1;
    const ox = cx + this.gx * s * .10, oy = cy + this.gy * s * .08 + Math.sin(t * 1.1) * s * .02;
    const ex = this.gx * s * .07, ey = this.gy * s * .06;
    g.save(); g.translate(ox, oy);
    g.lineCap = 'round'; g.lineJoin = 'round';
    const lw = Math.max(this.mini ? 1.5 : 2.5, s * .085);
    g.lineWidth = lw; g.strokeStyle = this.rgba(A, .97); g.fillStyle = this.rgba(A, .97);
    if (!this.mini) { g.shadowColor = this.rgba(A, .9); g.shadowBlur = s * .24; }   // тень дорогая: в превью не нужна
    const eye = (x, y, rx, ry) => { g.beginPath(); g.ellipse(x + ex, y + ey, rx, Math.max(.5, ry * blink), 0, 0, TAU); g.fill(); };
    const arc2 = (x0, y0, cxp, cyp, x1, y1) => { g.beginPath(); g.moveTo(x0, y0); g.quadraticCurveTo(cxp, cyp, x1, y1); g.stroke(); };
    // открытый рот «D»: верхняя линия и нижняя дуга
    const dMouth = (y, wd, hh) => { g.beginPath(); g.moveTo(-wd, y); g.lineTo(wd, y); g.quadraticCurveTo(0, y + 2 * hh, -wd, y); g.closePath(); g.fill(); g.stroke(); };
    const oMouth = (y, rx, ry) => { g.beginPath(); g.ellipse(0, y, rx, ry, 0, 0, TAU); g.fill(); };
    const sad = st === 'thinking' ? .05 : 0;
    switch (kind) {
      case 'cat': {                                     // :3
        eye(-.5 * s, -.18 * s, .085 * s, .1 * s * es); eye(.5 * s, -.18 * s, .085 * s, .1 * s * es);
        const y = .26 * s, d = (.24 - sad * 2) * s + mo * .1 * s;
        arc2(-.30 * s, y, -.15 * s, y + d, 0, y); arc2(0, y, .15 * s, y + d, .30 * s, y);
        if (mo > .1) oMouth(y + .1 * s + mo * .06 * s, .08 * s, mo * .13 * s);
        g.shadowBlur = 0; g.lineWidth = Math.max(1.2, s * .03); g.strokeStyle = this.rgba(A, .45);
        for (const sg of [-1, 1]) for (let i = -1; i <= 1; i++) arc2(sg * .78 * s, (.08 + i * .1) * s, sg * .95 * s, (.05 + i * .17) * s, sg * 1.12 * s, (.02 + i * .24) * s);
        break;
      }
      case 'calm': {                                    // •_•
        eye(-.46 * s, -.1 * s, .075 * s, .075 * s * es); eye(.46 * s, -.1 * s, .075 * s, .075 * s * es);
        const y = .34 * s;
        if (mo > .08) oMouth(y, .2 * s, (.03 + .15 * mo) * s);
        else arc2(-.2 * s, y, 0, y + .02 * s, .2 * s, y);
        break;
      }
      case 'happy': {                                   // ^_^
        for (const sg of [-1, 1]) { const x = sg * .46 * s + ex, y = -.12 * s + ey, hh = .2 * s * Math.max(.25, blink) * es; arc2(x - .14 * s, y + .06 * s, x, y + .06 * s - hh * 2, x + .14 * s, y + .06 * s); }
        dMouth(.26 * s, .3 * s, (.14 + .3 * mo) * s);
        break;
      }
      case 'robot': {                                   // светодиодное лицо
        const ew = (st === 'thinking' ? .27 : .2) * s, eh = (st === 'thinking' ? .05 : .15) * s * es * blink + .01 * s;
        const sc = st === 'thinking' ? Math.sin(t * 3) * .12 * s : 0;
        for (const sg of [-1, 1]) { this.rrect(g, sg * .46 * s - ew / 2 + sc + ex, -.2 * s - eh / 2 + ey, ew, eh, eh / 2); g.fill(); }
        const bars = 7, bw = .06 * s, gap = .035 * s, x0 = -(bars * bw + (bars - 1) * gap) / 2;
        for (let i = 0; i < bars; i++) {
          const hh = (.035 + mo * .34 * (.35 + .65 * Math.abs(Math.sin(t * 9 + i * 1.3)))) * s;
          this.rrect(g, x0 + i * (bw + gap), .36 * s - hh / 2, bw, hh, bw / 2); g.fill();
        }
        break;
      }
      case 'cool': {                                    // ¬‿¬
        for (const sg of [-1, 1]) {
          const x = sg * .46 * s + ex, y = -.14 * s + ey;
          g.beginPath(); g.ellipse(x, y, .115 * s, Math.max(.4, .1 * s * blink * es), 0, 0, Math.PI); g.fill();
          g.beginPath(); g.moveTo(x - .15 * s, y); g.lineTo(x + .15 * s, y); g.stroke();
        }
        if (mo > .1) oMouth(.36 * s, .17 * s, mo * .15 * s);
        else arc2(-.3 * s, .34 * s, .05 * s, .5 * s, .32 * s, .24 * s);
        break;
      }
      case 'wow': {                                     // o_o
        g.lineWidth = Math.max(2, s * .06);
        for (const sg of [-1, 1]) {
          const x = sg * .46 * s + ex, y = -.14 * s + ey, r = .14 * s * es;
          g.beginPath(); g.ellipse(x, y, r, Math.max(.5, r * blink), 0, 0, TAU); g.stroke();
          g.beginPath(); g.arc(x + this.gx * r * .45, y + this.gy * r * .4, r * .38, 0, TAU); g.fill();
        }
        g.lineWidth = lw;
        g.beginPath(); g.ellipse(0, .36 * s, (.07 + .06 * mo) * s, (.05 + .2 * mo) * s, 0, 0, TAU);
        mo > .1 ? g.fill() : g.stroke();
        break;
      }
      case 'kawaii': {                                  // UwU
        for (const sg of [-1, 1]) {
          const x = sg * .46 * s + ex, y = -.16 * s + ey;
          g.beginPath(); g.arc(x, y, .1 * s * es, 0, Math.PI * Math.max(.2, blink)); g.stroke();
        }
        const y = .28 * s;
        arc2(-.14 * s, y, -.07 * s, y + .14 * s, 0, y); arc2(0, y, .07 * s, y + .14 * s, .14 * s, y);
        if (mo > .1) oMouth(y + .1 * s, .06 * s, mo * .12 * s);
        g.shadowBlur = 0; g.fillStyle = 'rgba(255,120,165,.30)';
        for (const sg of [-1, 1]) { g.beginPath(); g.ellipse(sg * .74 * s, .14 * s, .13 * s, .075 * s, 0, 0, TAU); g.fill(); }
        break;
      }
      case 'sad': {                                     // :(
        eye(-.46 * s, -.12 * s, .085 * s, .11 * s * es); eye(.46 * s, -.12 * s, .085 * s, .11 * s * es);
        g.lineWidth = Math.max(lw * .8, s * .06);
        arc2(-.66 * s, -.32 * s, -.46 * s, -.4 * s, -.28 * s, -.46 * s); arc2(.66 * s, -.32 * s, .46 * s, -.4 * s, .28 * s, -.46 * s);
        g.lineWidth = lw;
        const y = .44 * s;
        if (mo > .1) oMouth(y - .02 * s, .13 * s, mo * .12 * s);
        else arc2(-.28 * s, y, 0, y - .3 * s, .28 * s, y);
        break;
      }
      default: {                                        // smile  :)
        eye(-.46 * s, -.2 * s, .095 * s, .15 * s * es); eye(.46 * s, -.2 * s, .095 * s, .15 * s * es);
        const y = .3 * s;
        if (mo > .08) dMouth(y, .3 * s, (.08 + .34 * mo) * s);
        else arc2(-.34 * s, y, 0, y + (.5 - sad * 6) * s * .68, .34 * s, y);
      }
    }
    g.restore();
  }
  frame(ts) {
    if (this.dead) return;
    if (this.mini) {                                  // превью в настройках: умирает вместе с канвасом, на скрытом не рисует
      if (!this.c.isConnected) { this.destroy(); return; }
      if (!this.c.offsetParent) { this.last = ts; return; }
    }
    if (this.paused || document.hidden) { this.last = ts; return; }
    // превью — 20 к/с, главный аватар в покое — 30 к/с, при речи/мысли — полная частота
    const fps = this.fps || (this.state === 'idle' ? 30 : 60);
    const minGap = 1000 / Math.min(this.reduce ? 10 : fps, this.mini ? 15 : 60) - 0.8;
    if (minGap && ts - this.last < minGap) { this.schedule(); return; }
    const dt = Math.min(0.05, (ts - this.last) / 1000); this.last = ts;
    const g = this.g, w = this.w, h = this.h, cx = w / 2, cy = h / 2 - h * 0.04;
    const R = Math.min(w, h * 0.92) * 0.46, st = this.state, A = this.col.a, B = this.col.b;
    const speed = {idle:.36,listening:.53,recognizing:.84,thinking:1.1,executing:1.45,speaking:.6}[st] ?? .24;
    this.speed=(this.speed??speed)+(speed-(this.speed??speed))*(1-Math.exp(-dt*5));
    if(!this.reduce){this.t+=dt;this.rot+=dt*this.speed;}
    const ease = this.target > this.level ? .35 : .12;
    this.level += (this.target - this.level) * ease;
    let L = this.level;
    if (st === 'idle') L = .10 + .05 * Math.sin(this.t * 1.4);
    if (st === 'thinking') L = .22 + .12 * Math.sin(this.t * 7);
    if(this.reduce)L=0.12;
    this.dt = this.reduce ? 0 : dt;
    if(this.style==='aurora'){
      this.drawAurora(g,cx,cy,R,L,A,B);
      this.schedule();return;
    }
    if (this.style === 'face' || this.style === 'facesphere' || this.style === 'sphere') {
      this.drawOrbFace(g, w, h, cx, cy, R, st, L, A, B);
      this.schedule();
      return;
    }
    const ultron = this.style === 'ultron', friday = this.style === 'friday';
    const sides = ultron ? 6 : 0;
    g.clearRect(0, 0, w, h);
    if (ultron && !this.reduce) {
      if (this.glitch > 0) { this.glitch--; g.save(); g.translate((Math.random() - .5) * 8, 0); }
      else if (Math.random() < .004) this.glitch = 3;
    }
    // свечение
    let gr = g.createRadialGradient(cx, cy, 0, cx, cy, R * 1.25);
    gr.addColorStop(0, this.rgba(A, .16 + .30 * L)); gr.addColorStop(.55, this.rgba(B, .06 + .08 * L)); gr.addColorStop(1, this.rgba(B, 0));
    g.fillStyle = gr; g.fillRect(0, 0, w, h);
    // частицы
    const pn = friday ? 90 : 55;
    for (let i = 0; i < pn; i++) {
      const p = this.parts[i]; p.a += p.s * this.dt * (1 + L * 2);
      const rr = R * (p.r + .03 * Math.sin(this.t * .8 + p.p) + .05 * L);
      g.fillStyle = this.rgba(A, .25 + .35 * Math.abs(Math.sin(this.t + p.p)));
      g.beginPath(); g.arc(cx + Math.cos(p.a) * rr, cy + Math.sin(p.a) * rr, p.z, 0, 6.283); g.fill();
    }
    // волновое кольцо (отзывается на звук)
    const N = 140, wr = R * .80;
    for (let pass = 0; pass < 2; pass++) {
      g.beginPath();
      for (let i = 0; i <= N; i++) {
        const th = i / N * 6.283;
        const amp = R * (.012 + .075 * L) * (.55 + .45 * Math.sin(th * 7 + this.t * (4 + pass)) * Math.sin(th * 3 - this.t * 2.3)) * (pass ? -.6 : 1);
        const rr = this.rad(wr, th, sides) + amp, x = cx + Math.cos(th) * rr, y = cy + Math.sin(th) * rr;
        i ? g.lineTo(x, y) : g.moveTo(x, y);
      }
      g.closePath(); g.lineWidth = pass ? 1 : 1.8; g.strokeStyle = this.rgba(A, pass ? .35 : .85); g.stroke();
    }
    // широкие дуги
    const segs = friday ? 3 : 4, rc = R * .67;
    g.lineCap = 'butt';
    for (let i = 0; i < segs; i++) {
      const base = this.rot * 1.0 + i * 6.283 / segs;
      const len = (6.283 / segs) * (st === 'thinking' ? .35 + .25 * Math.sin(this.t * 3 + i) : .62);
      g.lineWidth = R * (friday ? .018 : .034); g.strokeStyle = this.rgba(i % 2 ? B : A, .55 + .35 * L);
      this.path(cx, cy, rc, base, base + len, sides); g.stroke();
    }
    // риски
    const ticks = 96, rt = R * .565;
    for (let i = 0; i < ticks; i++) {
      const th = -this.rot * .6 + i / ticks * 6.283, big = i % 8 === 0;
      const lit = Math.max(0, Math.cos(th * 2 - this.t * 3)) * L;
      g.strokeStyle = this.rgba(A, (big ? .9 : .38) + lit * .4); g.lineWidth = big ? 2 : 1;
      const r0 = rt, r1 = rt + R * (big ? .05 : .026 + .03 * lit);
      g.beginPath(); g.moveTo(cx + Math.cos(th) * r0, cy + Math.sin(th) * r0); g.lineTo(cx + Math.cos(th) * r1, cy + Math.sin(th) * r1); g.stroke();
    }
    // тонкое кольцо с разрывами
    g.lineWidth = 1.4;
    for (let i = 0; i < 3; i++) {
      const base = this.rot * 1.7 + i * 2.094; g.strokeStyle = this.rgba(A, .8);
      this.path(cx, cy, R * .46, base, base + 1.55, sides); g.stroke();
    }
    // катушки реактора
    const coils = 10, r0 = R * .27, r1 = R * .37;
    for (let i = 0; i < coils; i++) {
      const th = this.rot * .35 + i / coils * 6.283, d = .24;
      g.fillStyle = this.rgba(i % 2 ? A : B, .20 + .45 * L);
      g.beginPath();
      g.moveTo(cx + Math.cos(th - d * .6) * r0, cy + Math.sin(th - d * .6) * r0);
      g.lineTo(cx + Math.cos(th - d) * r1, cy + Math.sin(th - d) * r1);
      g.lineTo(cx + Math.cos(th + d) * r1, cy + Math.sin(th + d) * r1);
      g.lineTo(cx + Math.cos(th + d * .6) * r0, cy + Math.sin(th + d * .6) * r0);
      g.closePath(); g.fill(); g.strokeStyle = this.rgba(A, .5); g.lineWidth = 1; g.stroke();
    }
    // ядро
    const cr = R * .19 * (1 + .18 * L);
    gr = g.createRadialGradient(cx, cy, 0, cx, cy, cr * 1.8);
    gr.addColorStop(0, 'rgba(255,255,255,.98)'); gr.addColorStop(.35, this.rgba(A, .95)); gr.addColorStop(1, this.rgba(B, 0));
    g.fillStyle = gr; g.beginPath(); g.arc(cx, cy, cr * 1.8, 0, 6.283); g.fill();
    g.lineWidth = 2; g.strokeStyle = this.rgba(A, .9); g.beginPath(); g.arc(cx, cy, cr, 0, 6.283); g.stroke();
    // волны при прослушивании
    if (st === 'listening' && !this.reduce) {
      if (this.level > .22 && this.t - this.lastRipple > .4) { this.ripples.push(this.t); this.lastRipple = this.t; }
    }
    this.ripples = this.ripples.filter(t0 => this.t - t0 < 1.8);
    for (const t0 of this.ripples) {
      const k = (this.t - t0) / 1.8; g.strokeStyle = this.rgba(A, .5 * (1 - k)); g.lineWidth = 2;
      g.beginPath(); g.arc(cx, cy, R * (.22 + .85 * k), 0, 6.283); g.stroke();
    }
    // сканер при размышлении
    if (st === 'thinking') {
      for (let i = 0; i < 14; i++) {
        const a = this.t * 3.2 - i * .06;
        g.strokeStyle = this.rgba(A, .8 * (1 - i / 14)); g.lineWidth = 2.5;
        g.beginPath(); g.arc(cx, cy, R * .93, a, a + .05); g.stroke();
      }
    }
    if (ultron && this.glitch > 0 && !this.reduce) g.restore();
    this.schedule();
  }
}
Avatar.FACES = ['smile', 'cat', 'calm', 'happy', 'robot', 'cool', 'wow', 'kawaii', 'sad'];
// эмоция ответа → какое лицо показать в режиме «авто»
Avatar.EMO = { neutral: 'smile', joy: 'happy', cute: 'kawaii', joke: 'cool', surprise: 'wow', sad: 'sad', tech: 'robot', cat: 'cat', calm: 'calm' };
window.Avatar = Avatar;
