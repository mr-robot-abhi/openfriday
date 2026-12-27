/* Friday Holographic HUD Core Engine (60fps Canvas2D, zero dependencies) */
(() => {
  'use strict';

  const state = {
    mode: 'idle', // idle | listening | thinking | speaking
    t: 0,
    last: 0,
    energy: 0.25,
    targetEnergy: 0.25,
    bootActive: false,
    reducedMotion: window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches,
  };

  const MODE_CFG = {
    idle:      { energy: 0.26, c1: '#00e5ff', c2: '#3b82f6', c3: '#6366f1', label: 'CORE STANDBY' },
    listening: { energy: 0.85, c1: '#00f0ff', c2: '#4f46e5', c3: '#c084fc', label: 'VOICE CAPTURE' },
    thinking:  { energy: 0.96, c1: '#38bdf8', c2: '#818cf8', c3: '#a855f7', label: 'NEURAL SYNTHESIS' },
    speaking:  { energy: 1.0,  c1: '#00e5ff', c2: '#3b82f6', c3: '#d946ef', label: 'VOCAL OUTPUT' },
  };

  function setupCanvas(el) {
    if (!el) return null;
    const ctx = el.getContext('2d');
    const resize = () => {
      const rect = el.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = Math.max(1, Math.round(rect.width));
      const h = Math.max(1, Math.round(rect.height));
      if (el.width !== Math.round(w * dpr) || el.height !== Math.round(h * dpr)) {
        el.width = Math.round(w * dpr);
        el.height = Math.round(h * dpr);
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      el._w = w;
      el._h = h;
    };
    resize();
    if (window.ResizeObserver) {
      new ResizeObserver(resize).observe(el);
    } else {
      window.addEventListener('resize', resize);
    }
    return { el, ctx, resize };
  }

  function hexToRgba(hex, a) {
    const c = hex.replace('#', '');
    const n = parseInt(c, 16);
    return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
  }

  function drawArcReactor(ctx, cx, cy, r, t, cfg, intensity = 1) {
    ctx.save();
    ctx.translate(cx, cy);

    // Outer ambient bloom
    const glow = ctx.createRadialGradient(0, 0, r * 0.08, 0, 0, r * 1.15);
    glow.addColorStop(0, hexToRgba(cfg.c1, 0.28 * intensity));
    glow.addColorStop(0.42, hexToRgba(cfg.c2, 0.14 * intensity));
    glow.addColorStop(0.75, hexToRgba(cfg.c3, 0.05 * intensity));
    glow.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(0, 0, r * 1.15, 0, Math.PI * 2);
    ctx.fill();

    // Outer degree tick ring
    ctx.save();
    ctx.rotate(t * 0.12);
    const ticks = 72;
    for (let i = 0; i < ticks; i++) {
      const a = (i / ticks) * Math.PI * 2;
      const major = i % 6 === 0;
      const len = major ? r * 0.11 : r * 0.05;
      const r0 = r * 0.87;
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * r0, Math.sin(a) * r0);
      ctx.lineTo(Math.cos(a) * (r0 + len), Math.sin(a) * (r0 + len));
      ctx.strokeStyle = major ? hexToRgba(cfg.c1, 0.72) : hexToRgba(cfg.c2, 0.34);
      ctx.lineWidth = major ? 1.8 : 1;
      ctx.stroke();
    }
    ctx.restore();

    // Segmented counter-rotating orbital arcs
    const rings = [
      { rad: 0.82, w: 2.2, speed: -0.35, color: cfg.c1, alpha: 0.7, segs: [[0, 1.3], [1.9, 3.1], [3.7, 5.2]] },
      { rad: 0.74, w: 3.4, speed: 0.48,  color: cfg.c3, alpha: 0.52, segs: [[0.2, 1.15], [2.4, 3.9], [4.5, 5.6]] },
      { rad: 0.66, w: 1.5, speed: -0.62, color: cfg.c1, alpha: 0.55, segs: [[0, 2.2], [2.8, 5.8]] },
      { rad: 0.56, w: 4.0, speed: 0.25,  color: cfg.c2, alpha: 0.48, segs: [[0.1, 0.7], [1.2, 1.8], [2.3, 2.9], [3.4, 4.0], [4.5, 5.1], [5.4, 6.0]] },
    ];
    for (const rg of rings) {
      ctx.save();
      ctx.rotate(t * rg.speed);
      ctx.strokeStyle = hexToRgba(rg.color, rg.alpha);
      ctx.lineWidth = rg.w;
      ctx.lineCap = 'round';
      ctx.shadowColor = rg.color;
      ctx.shadowBlur = 10;
      for (const [a0, a1] of rg.segs) {
        ctx.beginPath();
        ctx.arc(0, 0, r * rg.rad, a0, a1);
        ctx.stroke();
      }
      ctx.restore();
    }

    // Fine crosshair axes
    ctx.strokeStyle = hexToRgba(cfg.c1, 0.22);
    ctx.lineWidth = 1;
    for (let i = 0; i < 4; i++) {
      const a = i * (Math.PI / 2);
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * r * 0.48, Math.sin(a) * r * 0.48);
      ctx.lineTo(Math.cos(a) * r * 1.04, Math.sin(a) * r * 1.04);
      ctx.stroke();
    }

    // Iconic triangular / hexagonal arc-reactor segments (Image 1 vibe)
    const pulse = 1 + Math.sin(t * 2.8) * 0.045 * intensity;
    ctx.save();
    ctx.scale(pulse, pulse);
    ctx.rotate(Math.sin(t * 0.5) * 0.04);

    // 6 outer trapezoidal core blocks
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI * 2 - Math.PI / 2;
      const spread = 0.34;
      const rIn = r * 0.28;
      const rOut = r * 0.42;
      ctx.beginPath();
      ctx.arc(0, 0, rOut, a - spread, a + spread);
      ctx.arc(0, 0, rIn, a + spread * 0.72, a - spread * 0.72, true);
      ctx.closePath();
      ctx.fillStyle = hexToRgba(cfg.c1, i % 2 === 0 ? 0.55 : 0.38);
      ctx.strokeStyle = hexToRgba('#e0f9ff', 0.85);
      ctx.lineWidth = 1.1;
      ctx.shadowColor = cfg.c1;
      ctx.shadowBlur = 14;
      ctx.fill();
      ctx.stroke();
    }

    // Inverted glowing center triangle
    const tr = r * 0.23;
    ctx.beginPath();
    for (let i = 0; i < 3; i++) {
      const a = (i / 3) * Math.PI * 2 + Math.PI / 2;
      const x = Math.cos(a) * tr;
      const y = Math.sin(a) * tr;
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.closePath();
    const tGrad = ctx.createRadialGradient(0, 0, 0, 0, 0, tr);
    tGrad.addColorStop(0, '#ffffff');
    tGrad.addColorStop(0.55, hexToRgba(cfg.c1, 0.92));
    tGrad.addColorStop(1, hexToRgba(cfg.c2, 0.55));
    ctx.fillStyle = tGrad;
    ctx.shadowColor = cfg.c1;
    ctx.shadowBlur = 22;
    ctx.fill();
    ctx.strokeStyle = '#ffffff';
    ctx.lineWidth = 1.4;
    ctx.stroke();
    ctx.restore();

    ctx.restore();
  }

  function drawListeningCore(ctx, cx, cy, r, t, cfg) {
    ctx.save();
    ctx.translate(cx, cy);

    // Expanding sonar wave pulses
    for (let i = 0; i < 3; i++) {
      const p = ((t * 0.65 + i / 3) % 1);
      const rr = r * (0.42 + p * 0.68);
      ctx.beginPath();
      ctx.arc(0, 0, rr, 0, Math.PI * 2);
      ctx.strokeStyle = hexToRgba(i % 2 === 0 ? cfg.c1 : cfg.c3, (1 - p) * 0.6);
      ctx.lineWidth = 2 * (1 - p) + 0.6;
      ctx.stroke();
    }

    // Glowing gradient ring
    const ringGrad = ctx.createLinearGradient(-r * 0.7, -r * 0.7, r * 0.7, r * 0.7);
    ringGrad.addColorStop(0, cfg.c1);
    ringGrad.addColorStop(0.5, cfg.c2);
    ringGrad.addColorStop(1, cfg.c3);
    ctx.save();
    ctx.rotate(t * 0.8);
    ctx.beginPath();
    ctx.arc(0, 0, r * 0.66, 0, Math.PI * 2);
    ctx.strokeStyle = ringGrad;
    ctx.lineWidth = 5;
    ctx.shadowColor = cfg.c3;
    ctx.shadowBlur = 20;
    ctx.stroke();
    ctx.restore();

    // Inner dashed ring
    ctx.save();
    ctx.rotate(-t * 1.1);
    ctx.setLineDash([8, 10]);
    ctx.beginPath();
    ctx.arc(0, 0, r * 0.52, 0, Math.PI * 2);
    ctx.strokeStyle = hexToRgba(cfg.c1, 0.75);
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.restore();

    // Sound arcs left & right
    for (const dir of [-1, 1]) {
      for (let k = 0; k < 2; k++) {
        const wave = 0.5 + 0.5 * Math.sin(t * 7 - k * 1.2);
        ctx.beginPath();
        const rad = r * (0.78 + k * 0.14);
        ctx.arc(0, 0, rad, dir > 0 ? -0.55 : Math.PI - 0.55, dir > 0 ? 0.55 : Math.PI + 0.55);
        ctx.strokeStyle = hexToRgba(k === 0 ? cfg.c1 : cfg.c3, 0.3 + wave * 0.6);
        ctx.lineWidth = 2.4;
        ctx.lineCap = 'round';
        ctx.stroke();
      }
    }

    // Center glowing mic icon
    const s = r * 0.0155;
    ctx.save();
    ctx.scale(s, s);
    ctx.fillStyle = '#e8fcff';
    ctx.strokeStyle = '#e8fcff';
    ctx.shadowColor = cfg.c1;
    ctx.shadowBlur = 18;
    // Capsule
    ctx.beginPath();
    ctx.roundRect(-7, -19, 14, 24, 7);
    ctx.fill();
    // Stand arc
    ctx.lineWidth = 2.8;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.arc(0, -1, 13, 0.1, Math.PI - 0.1);
    ctx.stroke();
    // Stem + base
    ctx.beginPath();
    ctx.moveTo(0, 12);
    ctx.lineTo(0, 20);
    ctx.moveTo(-8, 20);
    ctx.lineTo(8, 20);
    ctx.stroke();
    ctx.restore();

    ctx.restore();
  }

  // Precomputed 3D neural brain/cortex nodes for "thinking" state
  const BRAIN_NODES = [];
  const BRAIN_EDGES = [];
  (() => {
    const count = 44;
    for (let i = 0; i < count; i++) {
      // Fibonacci sphere sculpted slightly into a brain silhouette (wider front-back, slight center fissure)
      const y = 1 - (i / (count - 1)) * 2;
      const rad = Math.sqrt(Math.max(0, 1 - y * y));
      const theta = 2.399963229728653 * i;
      let x = Math.cos(theta) * rad;
      let z = Math.sin(theta) * rad;
      const side = x >= 0 ? 1 : -1;
      x = x * 0.88 + side * 0.06;
      const yy = y * 0.68 - Math.abs(Math.sin(theta)) * 0.04;
      const zz = z * 1.02;
      BRAIN_NODES.push({ x, y: yy, z: zz, phase: i * 0.71 });
    }
    for (let i = 0; i < count; i++) {
      for (let j = i + 1; j < count; j++) {
        const dx = BRAIN_NODES[i].x - BRAIN_NODES[j].x;
        const dy = BRAIN_NODES[i].y - BRAIN_NODES[j].y;
        const dz = BRAIN_NODES[i].z - BRAIN_NODES[j].z;
        const d = Math.hypot(dx, dy, dz);
        if (d < 0.62) BRAIN_EDGES.push([i, j, d]);
      }
    }
  })();

  function drawThinkingCore(ctx, cx, cy, r, t, cfg) {
    ctx.save();
    ctx.translate(cx, cy);

    // Neural ambient aura
    const aura = ctx.createRadialGradient(0, 0, r * 0.05, 0, 0, r * 1.05);
    aura.addColorStop(0, hexToRgba(cfg.c3, 0.25));
    aura.addColorStop(0.5, hexToRgba(cfg.c1, 0.14));
    aura.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = aura;
    ctx.beginPath();
    ctx.arc(0, 0, r * 1.05, 0, Math.PI * 2);
    ctx.fill();

    // Tilted electron orbital rings
    for (let k = 0; k < 3; k++) {
      ctx.save();
      ctx.rotate(k * 1.05 + t * 0.28 * (k % 2 ? -1 : 1));
      ctx.scale(1, 0.36);
      ctx.beginPath();
      ctx.arc(0, 0, r * 0.94, 0, Math.PI * 2);
      ctx.strokeStyle = hexToRgba(k === 1 ? cfg.c3 : cfg.c1, 0.38);
      ctx.lineWidth = 1.4;
      ctx.stroke();
      const ea = t * (1.8 + k * 0.45);
      ctx.beginPath();
      ctx.arc(Math.cos(ea) * r * 0.94, Math.sin(ea) * r * 0.94, 3.6, 0, Math.PI * 2);
      ctx.fillStyle = k === 1 ? '#e879f9' : '#67e8f9';
      ctx.shadowColor = k === 1 ? cfg.c3 : cfg.c1;
      ctx.shadowBlur = 12;
      ctx.fill();
      ctx.restore();
    }

    // Rotate 3D brain mesh
    const ry = t * 0.68;
    const rx = Math.sin(t * 0.38) * 0.24;
    const cosY = Math.cos(ry), sinY = Math.sin(ry);
    const cosX = Math.cos(rx), sinX = Math.sin(rx);
    const scale = r * 0.62;

    const proj = BRAIN_NODES.map(n => {
      const x1 = n.x * cosY - n.z * sinY;
      const z1 = n.x * sinY + n.z * cosY;
      const y2 = n.y * cosX - z1 * sinX;
      const z2 = n.y * sinX + z1 * cosX;
      const p = 1 / (2.6 - z2 * 0.6);
      return { x: x1 * scale * p * 2.1, y: y2 * scale * p * 2.1, z: z2, phase: n.phase };
    });

    // Draw synaptic edges
    for (let k = 0; k < BRAIN_EDGES.length; k++) {
      const [i, j] = BRAIN_EDGES[k];
      const a = proj[i], b = proj[j];
      const depth = ((a.z + b.z) * 0.5 + 1.1) / 2.2;
      const pulse = 0.5 + 0.5 * Math.sin(t * 4.5 + k * 0.45);
      const col = (k % 3 === 0) ? cfg.c3 : cfg.c1;
      ctx.strokeStyle = hexToRgba(col, Math.max(0.08, (0.14 + depth * 0.38) * (0.55 + pulse * 0.6)));
      ctx.lineWidth = 0.9 + depth * 0.8;
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
      ctx.stroke();
    }

    // Draw glowing nodes
    for (const p of proj) {
      const depth = (p.z + 1.1) / 2.2;
      const fire = 0.6 + 0.4 * Math.sin(t * 5.2 + p.phase);
      const nr = (1.6 + depth * 2.4) * (0.85 + fire * 0.25);
      ctx.beginPath();
      ctx.arc(p.x, p.y, nr, 0, Math.PI * 2);
      ctx.fillStyle = hexToRgba(fire > 0.85 ? '#ffffff' : (depth > 0.55 ? cfg.c1 : cfg.c3), 0.35 + depth * 0.65);
      ctx.shadowColor = depth > 0.5 ? cfg.c1 : cfg.c3;
      ctx.shadowBlur = 10 * fire;
      ctx.fill();
    }

    ctx.restore();
  }

  function drawSpeakingCore(ctx, cx, cy, r, t, cfg) {
    ctx.save();
    ctx.translate(cx, cy);

    // Outer radiant ring
    const grad = ctx.createLinearGradient(-r, 0, r, 0);
    grad.addColorStop(0, cfg.c1);
    grad.addColorStop(0.5, cfg.c2);
    grad.addColorStop(1, cfg.c3);
    ctx.beginPath();
    ctx.arc(0, 0, r * 0.72, 0, Math.PI * 2);
    ctx.strokeStyle = grad;
    ctx.lineWidth = 3.5;
    ctx.shadowColor = cfg.c1;
    ctx.shadowBlur = 18;
    ctx.stroke();

    // Radial spectrum spikes
    const bars = 56;
    for (let i = 0; i < bars; i++) {
      const a = (i / bars) * Math.PI * 2 + t * 0.35;
      const wave = Math.abs(Math.sin(t * 6.4 + i * 0.52)) * 0.6 + Math.abs(Math.cos(t * 3.8 - i * 0.9)) * 0.4;
      const len = r * (0.06 + wave * 0.24);
      const r0 = r * 0.75;
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * r0, Math.sin(a) * r0);
      ctx.lineTo(Math.cos(a) * (r0 + len), Math.sin(a) * (r0 + len));
      ctx.strokeStyle = hexToRgba(i / bars > 0.5 ? cfg.c3 : cfg.c1, 0.5 + wave * 0.5);
      ctx.lineWidth = 2.4;
      ctx.lineCap = 'round';
      ctx.stroke();
    }

    // Inner horizontal equalizer bars (matching Image 3 "SPEAKING")
    const innerBars = 19;
    const span = r * 1.04;
    for (let i = 0; i < innerBars; i++) {
      const u = i / (innerBars - 1);
      const env = Math.sin(u * Math.PI);
      const h = r * (0.06 + env * 0.62 * (0.35 + 0.65 * Math.abs(Math.sin(t * 8.2 + i * 0.68))));
      const x = -span / 2 + u * span;
      ctx.strokeStyle = hexToRgba(u < 0.55 ? cfg.c1 : cfg.c3, 0.92);
      ctx.lineWidth = 3.2;
      ctx.lineCap = 'round';
      ctx.shadowColor = u < 0.55 ? cfg.c1 : cfg.c3;
      ctx.shadowBlur = 12;
      ctx.beginPath();
      ctx.moveTo(x, -h / 2);
      ctx.lineTo(x, h / 2);
      ctx.stroke();
    }

    ctx.restore();
  }

  function drawCoreCanvas(surface, t, cfg) {
    const { ctx, el } = surface;
    const w = el._w || 220, h = el._h || 220;
    ctx.clearRect(0, 0, w, h);
    const cx = w / 2, cy = h / 2, r = Math.min(w, h) * 0.43;
    if (state.mode === 'listening') drawListeningCore(ctx, cx, cy, r, t, cfg);
    else if (state.mode === 'thinking') drawThinkingCore(ctx, cx, cy, r, t, cfg);
    else if (state.mode === 'speaking') drawSpeakingCore(ctx, cx, cy, r, t, cfg);
    else drawArcReactor(ctx, cx, cy, r, t, cfg, 1);
  }

  function drawWaveform(surface, t, cfg, energy) {
    const { ctx, el } = surface;
    const w = el._w || 600, h = el._h || 56;
    ctx.clearRect(0, 0, w, h);
    const mid = h / 2;
    const bars = Math.max(44, Math.min(96, Math.floor(w / 9)));
    const grad = ctx.createLinearGradient(0, 0, w, 0);
    grad.addColorStop(0, hexToRgba(cfg.c1, 0.15));
    grad.addColorStop(0.25, cfg.c1);
    grad.addColorStop(0.55, cfg.c2);
    grad.addColorStop(0.8, cfg.c3);
    grad.addColorStop(1, hexToRgba(cfg.c3, 0.15));

    // Baseline glowing rail
    ctx.strokeStyle = grad;
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    ctx.moveTo(0, mid);
    ctx.lineTo(w, mid);
    ctx.stroke();

    // Vertical spectrum bars
    const speed = state.mode === 'idle' ? 2.1 : state.mode === 'thinking' ? 5.2 : 8.5;
    for (let i = 0; i < bars; i++) {
      const u = i / (bars - 1);
      const env = Math.pow(Math.sin(u * Math.PI), 1.35);
      const s1 = Math.sin(t * speed + i * 0.42);
      const s2 = Math.cos(t * (speed * 0.67) - i * 0.77);
      const amp = (0.2 + 0.8 * Math.abs(s1 * 0.6 + s2 * 0.4)) * env * energy;
      const bh = Math.max(2, amp * (h * 0.86));
      const x = u * w;
      const col = u < 0.5 ? cfg.c1 : (u < 0.72 ? cfg.c2 : cfg.c3);
      ctx.strokeStyle = hexToRgba(col, 0.35 + env * 0.65);
      ctx.lineWidth = Math.max(2, (w / bars) * 0.42);
      ctx.lineCap = 'round';
      ctx.beginPath();
      ctx.moveTo(x, mid - bh / 2);
      ctx.lineTo(x, mid + bh / 2);
      ctx.stroke();
    }
  }

  // Precomputed procedural dot globe (lat/lon + pseudo-continents)
  const GLOBE_DOTS = [];
  (() => {
    for (let lat = -70; lat <= 70; lat += 12) {
      const phi = (lat * Math.PI) / 180;
      const cols = Math.max(8, Math.round(28 * Math.cos(phi)));
      for (let c = 0; c < cols; c++) {
        const lon = (c / cols) * 360 - 180;
        const lam = (lon * Math.PI) / 180;
        // Procedural landmass clustering for authentic cyber-Earth feel
        const land =
          Math.sin(phi * 2.1 + 0.4) * Math.cos(lam * 1.4 - 0.5) +
          0.55 * Math.cos(phi * 3.4 - lam * 2.1) +
          0.35 * Math.sin(lam * 3.0 + phi * 1.6);
        GLOBE_DOTS.push({ phi, lam, land: land > 0.25, beacon: land > 0.92 });
      }
    }
  })();

  function drawGlobe(surface, t, cfg) {
    const { ctx, el } = surface;
    const w = el._w || 180, h = el._h || 140;
    ctx.clearRect(0, 0, w, h);
    const cx = w / 2, cy = h / 2, r = Math.min(w, h) * 0.38;

    // Soft sphere glow
    const bg = ctx.createRadialGradient(cx, cy, r * 0.1, cx, cy, r * 1.25);
    bg.addColorStop(0, hexToRgba(cfg.c2, 0.22));
    bg.addColorStop(0.65, hexToRgba(cfg.c1, 0.08));
    bg.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = bg;
    ctx.beginPath();
    ctx.arc(cx, cy, r * 1.25, 0, Math.PI * 2);
    ctx.fill();

    // Tilted orbital rings
    for (let k = 0; k < 2; k++) {
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(k === 0 ? -0.34 : 0.42);
      ctx.scale(1, 0.32);
      ctx.beginPath();
      ctx.arc(0, 0, r * (1.28 + k * 0.16), 0, Math.PI * 2);
      ctx.strokeStyle = hexToRgba(k === 0 ? cfg.c1 : cfg.c3, 0.35);
      ctx.lineWidth = 1.1;
      ctx.stroke();
      const sa = t * (k === 0 ? 0.9 : -0.7) + k * 2.1;
      ctx.beginPath();
      ctx.arc(Math.cos(sa) * r * (1.28 + k * 0.16), Math.sin(sa) * r * (1.28 + k * 0.16), 2.5, 0, Math.PI * 2);
      ctx.fillStyle = k === 0 ? cfg.c1 : cfg.c3;
      ctx.shadowColor = k === 0 ? cfg.c1 : cfg.c3;
      ctx.shadowBlur = 8;
      ctx.fill();
      ctx.restore();
    }

    // Outer sphere silhouette
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.strokeStyle = hexToRgba(cfg.c1, 0.45);
    ctx.lineWidth = 1.2;
    ctx.stroke();

    // Rotate and project dots
    const spin = t * 0.32;
    const tilt = 0.28;
    const cosT = Math.cos(tilt), sinT = Math.sin(tilt);
    for (const d of GLOBE_DOTS) {
      const x0 = Math.cos(d.phi) * Math.sin(d.lam + spin);
      const y0 = Math.sin(d.phi);
      const z0 = Math.cos(d.phi) * Math.cos(d.lam + spin);
      const y1 = y0 * cosT - z0 * sinT;
      const z1 = y0 * sinT + z0 * cosT;
      if (z1 < -0.15) continue;
      const sx = cx + x0 * r;
      const sy = cy - y1 * r;
      const a = 0.18 + Math.max(0, z1) * 0.82;
      if (d.beacon) {
        const pulse = 1 + 0.35 * Math.sin(t * 4 + d.lam * 3);
        ctx.beginPath();
        ctx.arc(sx, sy, 2.2 * pulse, 0, Math.PI * 2);
        ctx.fillStyle = hexToRgba('#ffffff', a);
        ctx.shadowColor = cfg.c1;
        ctx.shadowBlur = 8;
        ctx.fill();
        ctx.shadowBlur = 0;
      } else {
        ctx.beginPath();
        ctx.arc(sx, sy, d.land ? 1.55 : 0.85, 0, Math.PI * 2);
        ctx.fillStyle = hexToRgba(d.land ? cfg.c1 : cfg.c2, d.land ? a * 0.92 : a * 0.26);
        ctx.fill();
      }
    }
  }

  // Ambient drifting particles
  const PARTICLES = [];
  for (let i = 0; i < 60; i++) {
    PARTICLES.push({
      x: Math.random(),
      y: Math.random(),
      vx: (Math.random() - 0.5) * 0.008,
      vy: -0.004 - Math.random() * 0.012,
      r: 0.7 + Math.random() * 1.9,
      c: i % 5 === 0 ? '#a855f7' : (i % 2 === 0 ? '#00e5ff' : '#3b82f6'),
      a: 0.15 + Math.random() * 0.45,
    });
  }

  function drawAmbient(surface, dt) {
    const { ctx, el } = surface;
    const w = el._w || window.innerWidth, h = el._h || window.innerHeight;
    ctx.clearRect(0, 0, w, h);
    for (const p of PARTICLES) {
      p.x += p.vx * dt;
      p.y += p.vy * dt;
      if (p.y < -0.02) { p.y = 1.02; p.x = Math.random(); }
      if (p.x < -0.02) p.x = 1.02;
      if (p.x > 1.02) p.x = -0.02;
      ctx.beginPath();
      ctx.arc(p.x * w, p.y * h, p.r, 0, Math.PI * 2);
      ctx.fillStyle = hexToRgba(p.c, p.a);
      ctx.fill();
    }
  }

  let ambientS, coreS, waveS, globeS, bootS;

  function tick(now) {
    if (!state.last) state.last = now;
    const dt = Math.min((now - state.last) / 1000, 0.05);
    state.last = now;
    if (!state.reducedMotion) state.t += dt;

    const cfg = MODE_CFG[state.mode] || MODE_CFG.idle;
    state.energy += (cfg.energy - state.energy) * Math.min(1, dt * 4.5);

    if (ambientS) drawAmbient(ambientS, state.reducedMotion ? 0 : dt);
    if (coreS) drawCoreCanvas(coreS, state.t, cfg);
    if (waveS) drawWaveform(waveS, state.t, cfg, state.energy);
    if (globeS) drawGlobe(globeS, state.t, cfg);
    if (bootS && state.bootActive) {
      const { ctx, el } = bootS;
      const w = el._w || 280, h = el._h || 280;
      ctx.clearRect(0, 0, w, h);
      drawArcReactor(ctx, w / 2, h / 2, Math.min(w, h) * 0.44, state.t * 1.9, MODE_CFG.idle, 1.25);
    }

    requestAnimationFrame(tick);
  }

  function setState(mode) {
    if (!MODE_CFG[mode]) return;
    state.mode = mode;
    document.body.dataset.hudState = mode;
    const lbl = document.getElementById('coreStateLabel');
    if (lbl) lbl.textContent = MODE_CFG[mode].label;
    document.querySelectorAll('[data-hud-mode]').forEach(el => {
      el.classList.toggle('active', el.dataset.hudMode === mode);
    });
  }

  let bootInterval = null;
  let bootLocked = false;
  let onBootReady = null;

  function showBoot(force = false) {
    const overlay = document.getElementById('bootOverlay');
    if (!overlay) return;
    if (bootInterval) { clearInterval(bootInterval); bootInterval = null; }
    state.bootActive = true;
    overlay.classList.remove('done');
    const bar = document.getElementById('bootBarFill');
    const txt = document.getElementById('bootStatusText');
    const hint = document.getElementById('bootHint');
    const gate = document.getElementById('unlockGate');
    if (bar) bar.style.width = '8%';
    if (txt) txt.textContent = 'INITIALIZING...';
    if (hint) hint.hidden = false;
    if (hint) hint.textContent = 'INITIALIZING CORE...';
    if (gate) gate.hidden = true;

    const msgs = ['INITIALIZING...', 'SYNCING NEURAL CORE...', 'VERIFYING UPLINK...', 'SYSTEMS ONLINE'];
    let step = 0;
    const finishAnim = () => {
      if (bootInterval) { clearInterval(bootInterval); bootInterval = null; }
      if (bar) bar.style.width = '100%';
      if (txt) txt.textContent = bootLocked ? 'AWAITING PASSCODE' : 'SYSTEMS ONLINE';
      if (typeof onBootReady === 'function') {
        onBootReady();
      } else if (!bootLocked) {
        dismissBoot();
      }
    };
    bootInterval = setInterval(() => {
      step++;
      if (bar) bar.style.width = `${Math.min(100, step * 25)}%`;
      if (txt) txt.textContent = msgs[Math.min(msgs.length - 1, step)];
      if (step >= 4) {
        clearInterval(bootInterval);
        bootInterval = null;
        setTimeout(finishAnim, 240);
      }
    }, 320);

    overlay.onclick = (e) => {
      if (e.target && e.target.closest && e.target.closest('#unlockGate')) return;
      if (bootLocked) {
        finishAnim();
        return;
      }
      finishAnim();
    };
  }

  function dismissBoot() {
    const overlay = document.getElementById('bootOverlay');
    if (bootInterval) { clearInterval(bootInterval); bootInterval = null; }
    if (overlay) overlay.classList.add('done');
    state.bootActive = false;
  }

  function setBootLocked(locked, cb) {
    bootLocked = !!locked;
    if (cb) onBootReady = cb;
  }

  // Synthesized sci-fi HUD chimes via Web Audio API (zero external audio files).
  let audioCtx = null;
  function playChime(kind = 'boot') {
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      if (!audioCtx) audioCtx = new AC();
      if (audioCtx.state === 'suspended') audioCtx.resume().catch(() => {});
      const now = audioCtx.currentTime;
      const playTone = (freq, start, dur, vol = 0.05, type = 'sine') => {
        const osc = audioCtx.createOscillator();
        const gain = audioCtx.createGain();
        osc.type = type;
        osc.frequency.setValueAtTime(freq, now + start);
        gain.gain.setValueAtTime(0.0001, now + start);
        gain.gain.exponentialRampToValueAtTime(vol, now + start + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + start + dur);
        osc.connect(gain);
        gain.connect(audioCtx.destination);
        osc.start(now + start);
        osc.stop(now + start + dur + 0.02);
      };
      if (kind === 'unlock') {
        playTone(523.25, 0, 0.14, 0.05);
        playTone(659.25, 0.09, 0.16, 0.05);
        playTone(783.99, 0.18, 0.24, 0.06);
      } else if (kind === 'pause') {
        playTone(440, 0, 0.09, 0.04, 'triangle');
        playTone(329.63, 0.07, 0.12, 0.04, 'triangle');
      } else if (kind === 'error') {
        playTone(220, 0, 0.14, 0.05, 'sawtooth');
        playTone(185, 0.11, 0.18, 0.05, 'sawtooth');
      } else {
        playTone(392, 0, 0.12, 0.04);
        playTone(587.33, 0.1, 0.18, 0.045);
      }
    } catch { /* ignore autoplay restrictions */ }
  }

  function triggerTaskBurst(title = 'Task Completed!') {
    const burst = document.getElementById('taskBurst');
    if (!burst) return;
    const sub = document.getElementById('taskBurstSub');
    if (sub) sub.textContent = title;
    burst.classList.add('show');
    clearTimeout(burst._timer);
    burst._timer = setTimeout(() => burst.classList.remove('show'), 1550);
  }

  function init() {
    ambientS = setupCanvas(document.getElementById('ambientCanvas'));
    coreS = setupCanvas(document.getElementById('coreCanvas'));
    waveS = setupCanvas(document.getElementById('waveCanvas'));
    globeS = setupCanvas(document.getElementById('globeCanvas'));
    bootS = setupCanvas(document.getElementById('bootCanvas'));

    setState('idle');
    showBoot(true);
    requestAnimationFrame(tick);
  }

  window.FridayHUD = {
    setState,
    getState: () => state.mode,
    replayBoot: () => showBoot(true),
    dismissBoot,
    setBootLocked,
    playChime,
    triggerTaskBurst,
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
