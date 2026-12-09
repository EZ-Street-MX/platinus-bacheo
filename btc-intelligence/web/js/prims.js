/* BTC Intelligence — primitives de series (dibujo en canvas, sin DOM por elemento).
   Burbujas, liquidaciones reales, mapa de calor de liquidaciones estimadas, perfil de volumen y footprint.
   Depende de app.js (chart, candles, state, ct, fmt, usd, hhmmss) y de lightweight-charts 5.x. */
"use strict";
const COL = {
  buy: "22,199,132", sell: "240,70,90",           // compra / venta agresiva (burbujas, perfil, footprint)
  liqLong: "255,95,162", liqShort: "63,208,255",  // liquidaciones REALES: largo liquidado (rosa) / corto liquidado (cian)
  estLong: "255,170,40", estShort: "150,105,255", // liquidaciones ESTIMADAS: largos (ámbar) / cortos (violeta)
  poc: "245,184,11",
};
const FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif";

/** Índice de la última vela con tiempo <= ts (segundos, ya con TZ); -1 si es anterior a la primera. */
function idxOfSec(ts) {
  const T = state.times; let lo = 0, hi = T.length - 1;
  if (hi < 0 || ts < T[0]) return -1;
  while (lo < hi) { const m = (lo + hi + 1) >> 1; if (T[m] <= ts) lo = m; else hi = m - 1; }
  return lo;
}
const idxOfMs = (t) => idxOfSec(ct(t));
function barSpacing() {
  const ts = chart.timeScale(), a = ts.logicalToCoordinate(0), b = ts.logicalToCoordinate(1);
  return a == null || b == null ? 6 : Math.abs(b - a);
}

/** Clase base: una sola vista de panel con zOrder configurable. */
class Prim {
  constructor(z) {
    this.z = z; this.on = true; this.hits = [];
    const self = this;
    this._views = [{ zOrder: () => self.z, renderer: () => ({ draw: (t) => self.render(t) }) }];
  }
  attached(p) { this._req = p.requestUpdate; }
  detached() { this._req = null; }
  paneViews() { return this._views; }
  updateAllViews() {}
  update() { if (this._req) this._req(); }
  render(target) { target.useMediaCoordinateSpace(({ context, mediaSize }) => { try { this.draw(context, mediaSize); } catch (e) { console.error(e); } }); }
}

function pill(ctx, x, y, text, bg, fg = "#fff", font = `600 10px ${FONT}`, align = "left") {
  ctx.font = font; const w = ctx.measureText(text).width + 10, h = 15;
  const x0 = align === "right" ? x - w : x;
  ctx.fillStyle = bg; ctx.beginPath(); ctx.roundRect ? ctx.roundRect(x0, y - h / 2, w, h, 4) : ctx.rect(x0, y - h / 2, w, h); ctx.fill();
  ctx.fillStyle = fg; ctx.textBaseline = "middle"; ctx.textAlign = "left"; ctx.fillText(text, x0 + 5, y + 0.5);
  return w;
}

/* ---------- burbujas: operaciones agresivas grandes ---------- */
const bubR = (usdv) => Math.min(20, Math.max(3, 0.022 * Math.sqrt(usdv)));
class Bubbles extends Prim {
  constructor() { super("normal"); this.items = []; }
  draw(ctx, { width, height }) {
    const ts = chart.timeScale(), hits = this.hits = [];
    const lg = ts.getVisibleLogicalRange(); if (!lg) return;
    const order = [];
    for (const it of this.items) {
      const i = idxOfMs(it.t); if (i < lg.from - 2 || i > lg.to + 2) continue;
      const x = ts.logicalToCoordinate(i), y = candles.priceToCoordinate(it.price);
      if (x == null || y == null || y < -20 || y > height + 20) continue;
      order.push({ it, x, y, r: bubR(it.usd) });
    }
    order.sort((a, b) => b.r - a.r);   // las pequeñas encima
    for (const o of order) {
      const c = o.it.sell ? COL.sell : COL.buy;
      ctx.beginPath(); ctx.arc(o.x, o.y, o.r, 0, 6.2832);
      ctx.fillStyle = `rgba(${c},.45)`; ctx.fill(); ctx.lineWidth = 1.2; ctx.strokeStyle = `rgba(${c},.95)`; ctx.stroke();
      hits.push(o);
    }
  }
}

/* ---------- absorción detectada por el motor (snapshot.orderflow): marcador discreto ---------- */
class Absorb extends Prim {
  constructor() { super("normal"); this.items = []; }
  draw(ctx, { width }) {
    const ts = chart.timeScale(); if (!state.times.length) return;
    for (const it of this.items) {
      const y = candles.priceToCoordinate(it.price); if (y == null) continue;
      const i = it.t != null ? idxOfMs(it.t) : state.times.length - 1;
      const x = i < 0 ? null : ts.logicalToCoordinate(i); if (x == null || x < -10 || x > width + 10) continue;
      const c = it.side === "sell" ? COL.sell : it.side === "buy" ? COL.buy : COL.poc;
      ctx.strokeStyle = `rgba(${c},.45)`; ctx.lineWidth = 1; ctx.setLineDash([3, 3]); ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(Math.min(width - 4, x + 60), y); ctx.stroke(); ctx.setLineDash([]);
      ctx.beginPath(); ctx.moveTo(x, y - 5); ctx.lineTo(x + 5, y); ctx.lineTo(x, y + 5); ctx.lineTo(x - 5, y); ctx.closePath();
      ctx.fillStyle = `rgba(${c},.25)`; ctx.fill(); ctx.strokeStyle = `rgba(${c},.9)`; ctx.stroke();
      ctx.font = `600 9px ${FONT}`; ctx.fillStyle = `rgba(${c},.9)`; ctx.textBaseline = "middle"; ctx.fillText("abs", x + 8, y - 8);
    }
  }
}

/* ---------- liquidaciones REALES: triángulos por lado liquidado ---------- */
class LiqReal extends Prim {
  constructor() { super("normal"); this.items = []; }
  draw(ctx, { height }) {
    const ts = chart.timeScale(), hits = this.hits = [];
    const lg = ts.getVisibleLogicalRange(); if (!lg) return;
    for (const it of this.items) {
      const i = idxOfMs(it.t); if (i < lg.from - 2 || i > lg.to + 2) continue;
      const x = ts.logicalToCoordinate(i), y = candles.priceToCoordinate(it.price);
      if (x == null || y == null || y < -20 || y > height + 20) continue;
      const s = Math.min(15, Math.max(4.5, 0.014 * Math.sqrt(it.usd))), long = it.side === "long", c = long ? COL.liqLong : COL.liqShort;
      ctx.beginPath();
      if (long) { ctx.moveTo(x - s, y - s * .85); ctx.lineTo(x + s, y - s * .85); ctx.lineTo(x, y + s * .9); }   // largo liquidado: ▼
      else { ctx.moveTo(x - s, y + s * .85); ctx.lineTo(x + s, y + s * .85); ctx.lineTo(x, y - s * .9); }        // corto liquidado: ▲
      ctx.closePath(); ctx.fillStyle = `rgba(${c},.85)`; ctx.fill(); ctx.lineWidth = 1; ctx.strokeStyle = "rgba(255,255,255,.85)"; ctx.stroke();
      hits.push({ it, x, y, r: s + 2, liq: true });
    }
  }
}

/* ---------- liquidaciones ESTIMADAS: mapa de calor en el tiempo + perfil horizontal ---------- */
class LiqHeat extends Prim {
  constructor() { super("bottom"); this.data = null; this.img = null; this.dirty = true; this.profileSide = "right"; }
  setData(d) { this.data = d; this.dirty = true; this.update(); }
  build() {
    this.dirty = false; this.img = null;
    const D = this.data; if (!D || !state.times.length) return;
    const snaps = (D.historial || []).filter((h) => h.bins && h.bins.length).slice().sort((a, b) => a.t - b.t);
    if (D.actual && D.actual.bins && D.actual.bins.length) snaps.push({ bin: D.actual.bin_usd, t: snaps.length ? Math.max(Date.now(), snaps[snaps.length - 1].t + 1) : Date.now(), bins: D.actual.bins });
    if (!snaps.length) return;
    let pmin = 1e12, pmax = 0, mx = 1;
    for (const s of snaps) for (const b of s.bins) { if (b[0] < pmin) pmin = b[0]; if (b[0] > pmax) pmax = b[0]; mx = Math.max(mx, b[1], b[2]); }
    let bin = Math.min(...snaps.map((s) => s.bin_usd || s.bin || 1e9), D.actual && D.actual.bin_usd > 0 ? D.actual.bin_usd : 1e9);
    if (!(bin > 0 && bin < 1e8)) { const ps = snaps[0].bins.map((b) => b[0]).sort((a, b) => a - b); const d = []; for (let k = 1; k < ps.length; k++) d.push(ps[k] - ps[k - 1]); d.sort((a, b) => a - b); bin = d.length ? d[d.length >> 1] : 10; }
    bin = Math.max(bin, (pmax - pmin) / 500);   // tope de filas del lienzo auxiliar
    const rows = Math.round((pmax - pmin) / bin) + 2;
    const i0 = Math.max(0, idxOfMs(snaps[0].t)), iN = state.times.length - 1, cols = iN - i0 + 1;
    if (cols < 1 || rows < 1) return;
    const img = new ImageData(cols, rows), px = img.data, cs = [];
    for (let k = 0; k < snaps.length; k++) cs.push(Math.max(0, idxOfMs(snaps[k].t) - i0));
    for (let k = 0; k < snaps.length; k++) {
      const c0 = cs[k], c1 = k + 1 < snaps.length ? Math.max(c0 + 1, cs[k + 1]) : cols;
      const sb = snaps[k].bin_usd || snaps[k].bin || bin, nr = Math.max(1, Math.round(sb / bin));
      for (const b of snaps[k].bins) {
        const rc = Math.round((b[0] - pmin) / bin), rEnd = rows - 1 - rc;   // fila central; la banda ocupa nr filas
        const rTop = Math.max(0, rEnd - (nr >> 1)), rBot = Math.min(rows - 1, rTop + nr - 1); if (rEnd < 0 || rEnd >= rows) continue;
        const l = b[1], s = b[2], long = l >= s, v = long ? l : s, a = Math.min(0.8, Math.sqrt(v / mx) * 0.85);
        if (a < 0.04) continue;
        const [R, G, B] = (long ? COL.estLong : COL.estShort).split(",");
        for (let r = rTop; r <= rBot; r++) for (let c = c0; c < c1; c++) { const p = (r * cols + c) * 4; px[p] = R; px[p + 1] = G; px[p + 2] = B; px[p + 3] = a * 255; }
      }
    }
    const off = document.createElement("canvas"); off.width = cols; off.height = rows; off.getContext("2d").putImageData(img, 0, 0);
    this.img = { off, cols, rows, i0, pmin: pmin - bin / 2, pmax: pmax + bin / 2, bin: 0 };
  }
  draw(ctx, { width, height }) {
    if (this.dirty) this.build();
    const I = this.img, ts = chart.timeScale();
    if (I) {
      const sp = barSpacing(), x0 = ts.logicalToCoordinate(I.i0), yT = candles.priceToCoordinate(I.pmax), yB = candles.priceToCoordinate(I.pmin);
      if (x0 != null && yT != null && yB != null) {
        ctx.save(); ctx.beginPath(); ctx.rect(0, 0, width, height); ctx.clip(); ctx.imageSmoothingEnabled = true;
        ctx.drawImage(I.off, x0 - sp / 2, yT, I.cols * sp, yB - yT); ctx.restore();
      }
    }
    // perfil horizontal (liquidación estimada actual por precio)
    const A = this.data && this.data.actual, bins = A && A.bins; if (!bins || !bins.length) return;
    let mx = 1; for (const b of bins) mx = Math.max(mx, b[1] + b[2]);
    const maxW = Math.min(width * 0.2, 130), left = this.profileSide === "left";
    const bw = A.bin_usd > 0 ? A.bin_usd : (bins.length > 1 ? Math.abs(bins[1][0] - bins[0][0]) : 10);
    for (const b of bins) {
      const y1 = candles.priceToCoordinate(b[0] + bw / 2), y2 = candles.priceToCoordinate(b[0] - bw / 2); if (y1 == null || y2 == null || y2 < 0 || y1 > height) continue;
      const h = Math.max(1, y2 - y1 - 0.5), wl = b[1] / mx * maxW, ws = b[2] / mx * maxW;
      const xs = left ? 0 : width - wl - ws;
      ctx.fillStyle = `rgba(${COL.estLong},.75)`; ctx.fillRect(xs, y1, wl, h);
      ctx.fillStyle = `rgba(${COL.estShort},.75)`; ctx.fillRect(xs + wl, y1, ws, h);
    }
  }
}

/* ---------- perfil de volumen del rango visible ---------- */
class VProfile extends Prim {
  constructor() { super("normal"); this.data = null; }
  setData(d) { this.data = d; this.update(); }
  draw(ctx, { width, height }) {
    const D = this.data; if (!D || !D.levels || !D.levels.length) return;
    const step = D.step || 1, maxW = Math.min(width * 0.24, 170);
    let mx = 1; for (const l of D.levels) mx = Math.max(mx, l[1] + l[2]);
    const right = width;
    for (const [p, buy, sell] of D.levels) {
      const y1 = candles.priceToCoordinate(p + step), y2 = candles.priceToCoordinate(p); if (y1 == null || y2 == null || y2 < 0 || y1 > height) continue;
      const h = Math.max(1, y2 - y1 - 0.6), wb = buy / mx * maxW, ws = sell / mx * maxW, isPoc = D.poc != null && Math.abs(p - D.poc) < step / 2 + 1e-9;
      const va = D.val != null && D.vah != null && p >= D.val - 1e-9 && p <= D.vah + 1e-9;
      const al = isPoc ? 0.95 : va ? 0.62 : 0.34;
      ctx.fillStyle = `rgba(${COL.buy},${al})`; ctx.fillRect(right - wb, y1, wb, h);
      ctx.fillStyle = `rgba(${COL.sell},${al})`; ctx.fillRect(right - wb - ws, y1, ws, h);
      if (isPoc) { ctx.strokeStyle = `rgba(${COL.poc},1)`; ctx.lineWidth = 1.5; ctx.strokeRect(right - wb - ws, y1, wb + ws, h); }
    }
    const line = (p, label, dash) => {
      const y = candles.priceToCoordinate(p); if (y == null || y < 0 || y > height) return;
      ctx.save(); ctx.setLineDash(dash); ctx.strokeStyle = `rgba(${COL.poc},.7)`; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(width - maxW - 6, y); ctx.lineTo(width, y); ctx.stroke(); ctx.restore();
      ctx.font = `600 9px ${FONT}`; ctx.fillStyle = `rgba(${COL.poc},1)`; ctx.textAlign = "right"; ctx.textBaseline = "bottom"; ctx.fillText(label, width - maxW - 8, y - 1);
    };
    if (D.poc != null) line(D.poc, "POC", []);
    if (D.vah != null) line(D.vah, "VAH", [4, 3]);
    if (D.val != null) line(D.val, "VAL", [4, 3]);
  }
}

/* ---------- footprint: venta × compra por precio dentro de cada vela ---------- */
const FP_MIN_PX = 14, FP_TEXT_PX = 44;
class Footprint extends Prim {
  constructor() { super("normal"); this.map = new Map(); this.step = 0; this.desde = null; this.zoomOk = false; }
  setData(d) {
    this.map.clear(); this.step = d.step || 0; this.desde = d.desde_ms || null;
    for (const b of d.bars || []) this.map.set(ct(b.t), b);
    this.update();
  }
  put(bar) { this.map.set(ct(bar.t), bar); this.update(); }
  draw(ctx, { width, height }) {
    const sp = barSpacing(), ts = chart.timeScale(), lg = ts.getVisibleLogicalRange();
    this.zoomOk = sp >= FP_MIN_PX;
    if (!lg) return;
    if (!this.zoomOk) {
      ctx.font = `600 12px ${FONT}`; ctx.textAlign = "center"; ctx.textBaseline = "middle";
      const msg = "acerca para ver el footprint", w = ctx.measureText(msg).width + 20;
      ctx.fillStyle = "rgba(11,14,17,.8)"; ctx.fillRect(width / 2 - w / 2, 10, w, 24); ctx.fillStyle = "#c8ced8"; ctx.fillText(msg, width / 2, 22);
      return;
    }
    const step = this.step || 1, T = state.times, withText = sp >= FP_TEXT_PX, bw = Math.max(6, sp * (withText ? 0.94 : 0.86));
    const rowPx = Math.abs((candles.priceToCoordinate(1000 + step) ?? 0) - (candles.priceToCoordinate(1000) ?? 0)) || 1;
    const minRow = withText ? 10 : 3, m = Math.max(1, Math.ceil(minRow / rowPx)), st = step * m;
    const fontPx = Math.max(8, Math.min(11, rowPx * m - 2));
    for (let i = Math.max(0, Math.floor(lg.from) - 1); i <= Math.min(T.length - 1, Math.ceil(lg.to) + 1); i++) {
      const bar = this.map.get(T[i]); if (!bar || !bar.levels || !bar.levels.length) continue;
      const cx = ts.logicalToCoordinate(i); if (cx == null || cx + bw < 0 || cx - bw > width) continue;
      // agrupar niveles si la altura de fila es demasiado pequeña
      const rows = new Map();
      for (const [p, buy, sell] of bar.levels) { const k = Math.floor((p + 1e-9) / st); const r = rows.get(k); if (r) { r.b += buy; r.s += sell; } else rows.set(k, { b: buy, s: sell }); }
      let mxv = 1, pocK = null, pocV = -1;
      for (const [k, r] of rows) { mxv = Math.max(mxv, r.b, r.s); const tv = r.b + r.s; if (tv > pocV) { pocV = tv; pocK = k; } }
      const x0 = cx - bw / 2, half = bw / 2;
      let lowY = 0;
      for (const [k, r] of rows) {
        const p = k * st, y1 = candles.priceToCoordinate(p + st), y2 = candles.priceToCoordinate(p); if (y1 == null || y2 == null || y2 < -5 || y1 > height + 5) continue;
        const h = Math.max(1, y2 - y1 - 0.5); if (y2 > lowY) lowY = y2;
        const up = rows.get(k + 1), dn = rows.get(k - 1);
        const bImb = dn && r.b >= 3 * Math.max(dn.s, 1e-9) && r.b > 0 && dn.s >= 0;   // compra a este precio vs venta un nivel abajo (diagonal)
        const sImb = up && r.s >= 3 * Math.max(up.b, 1e-9) && r.s > 0 && up.b >= 0;   // venta a este precio vs compra un nivel arriba (diagonal)
        const aS = 0.12 + 0.45 * (r.s / mxv), aB = 0.12 + 0.45 * (r.b / mxv);
        if (withText) {
          ctx.fillStyle = `rgba(${COL.sell},${sImb ? 0.85 : aS})`; ctx.fillRect(x0, y1, half - 0.5, h);
          ctx.fillStyle = `rgba(${COL.buy},${bImb ? 0.85 : aB})`; ctx.fillRect(x0 + half + 0.5, y1, half - 0.5, h);
          if (h >= 8) {
            ctx.font = `${sImb || bImb ? 700 : 500} ${fontPx}px ${FONT}`; ctx.textBaseline = "middle"; ctx.textAlign = "right";
            ctx.fillStyle = sImb ? "#fff" : "rgba(235,238,243,.85)"; ctx.fillText(num(r.s), x0 + half - 3, y1 + h / 2 + 0.5);
            ctx.textAlign = "left"; ctx.fillStyle = bImb ? "#fff" : "rgba(235,238,243,.85)"; ctx.fillText(num(r.b), x0 + half + 4, y1 + h / 2 + 0.5);
          }
        } else {
          const net = r.b - r.s, imb = bImb || sImb, c = net >= 0 ? COL.buy : COL.sell;
          ctx.fillStyle = `rgba(${imb ? (bImb ? COL.buy : COL.sell) : c},${imb ? 0.9 : 0.15 + 0.5 * Math.abs(net) / (mxv)})`; ctx.fillRect(x0, y1, bw, h);
        }
        if (k === pocK) { ctx.strokeStyle = `rgba(${COL.poc},1)`; ctx.lineWidth = 1.5; ctx.strokeRect(x0, y1, bw, h); }
      }
      // delta de la vela, abajo
      const d = bar.delta != null ? bar.delta : bar.levels.reduce((a, l) => a + l[1] - l[2], 0);
      if (lowY) {
        const txt = (withText ? "Δ " : "") + (d >= 0 ? "+" : "") + num(d);
        ctx.font = `700 ${withText ? 10 : 9}px ${FONT}`; const w = Math.min(bw + 4, ctx.measureText(txt).width + 8);
        ctx.fillStyle = d >= 0 ? `rgba(${COL.buy},.9)` : `rgba(${COL.sell},.9)`; ctx.fillRect(cx - w / 2, lowY + 3, w, 14);
        ctx.fillStyle = "#fff"; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText(txt, cx, lowY + 10.5);
      }
    }
  }
}
const num = (v) => { const a = Math.abs(v); return a >= 100 ? String(Math.round(v)) : a >= 10 ? v.toFixed(0) : a >= 1 ? v.toFixed(1) : v.toFixed(2); };

/* ---------- ABANICO de precio futuro (Predecir / Analizar): cuantiles 10/25/50/75/90 del CIERRE a 5m-1h (1m/5m) o 1h-24h (15m+) ----------
   Solo dibuja si snapshot.rango existe (data/rangecast.json validado con datos reales, por horizonte). No es dirección: la mediana
   punteada solo refleja el desvío estimado en calibración. Reserva espacio a la derecha de la última vela (rightOffset). */
const FAN_H = { "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400, "24h": 86400 };
const fanTf = () => (typeof TF_MS !== "undefined" && TF_MS[state.tf]) ? TF_MS[state.tf] / 1000 : 3600;
function fanHorizons() {
  const R = state.snap && state.snap.rango, H = R && R.horizontes; if (!H) return [];
  const want = fanTf() <= 300 ? ["5m", "15m", "30m", "1h"] : ["1h", "4h", "24h"];
  return want.filter((n) => H[n] && H[n].cierre && H[n].cierre.length === 5);
}
function fanOn() { return typeof pred !== "undefined" && typeof plan !== "undefined" && LY.get("range") && (pred.on || !!plan.data); }
class RangeBand extends Prim {
  constructor() { super("bottom"); }
  space() {   // reserva barras vacías a la derecha según el horizonte mostrado (máx. 40 % de lo visible)
    const ts = chart.timeScale(), hs = fanOn() ? fanHorizons() : [], tf = fanTf();
    let want = 6;
    if (hs.length) {
      const r = ts.getVisibleLogicalRange(), tot = r ? r.to - r.from : 100;
      want = Math.max(6, Math.min(Math.ceil(FAN_H[hs[hs.length - 1]] / tf) + 2, Math.round(tot * 0.4)));
    }
    if (Math.abs((ts.options().rightOffset || 0) - want) >= 1) ts.applyOptions({ rightOffset: want });
  }
  draw(ctx, { width, height }) {
    if (!fanOn()) return;
    const hs = fanHorizons(); if (!hs.length || !state.times.length || !state.snap.price) return;
    const H = state.snap.rango.horizontes, ts = chart.timeScale(), y = (p) => candles.priceToCoordinate(p), tf = fanTf();
    const i0 = idxOfSec(state.times[state.times.length - 1]), x0 = ts.logicalToCoordinate(i0), px = state.snap.price, y0 = y(px); if (x0 == null || y0 == null) return;
    const P = hs.map((n) => ({ n, x: ts.logicalToCoordinate(i0 + FAN_H[n] / tf), c: H[n].cierre.map(y) })).filter((o) => o.x != null && o.c.every((v) => v != null));
    if (!P.length) return;
    const poly = (ia, ib, fill) => {
      ctx.beginPath(); ctx.moveTo(x0, y0);
      for (const o of P) ctx.lineTo(o.x, o.c[ia]);
      for (let k = P.length - 1; k >= 0; k--) ctx.lineTo(P[k].x, P[k].c[ib]);
      ctx.closePath(); ctx.fillStyle = fill; ctx.fill();
    };
    ctx.save(); ctx.beginPath(); ctx.rect(0, 0, width, 4000); ctx.clip();
    poly(0, 4, "rgba(76,141,255,.14)"); poly(1, 3, "rgba(76,141,255,.22)");
    ctx.setLineDash([4, 4]); ctx.strokeStyle = "rgba(190,210,255,.85)"; ctx.lineWidth = 1.2; ctx.beginPath(); ctx.moveTo(x0, y0);
    for (const o of P) ctx.lineTo(o.x, o.c[2]); ctx.stroke(); ctx.setLineDash([]);
    ctx.font = `600 9px ${FONT}`; ctx.fillStyle = "rgba(190,210,255,.9)"; ctx.textAlign = "center"; ctx.textBaseline = "top";
    for (const o of P) { if (o.x < width - 14) ctx.fillText(o.n, o.x, Math.max(o.c[0], o.c[4]) + 3); }
    const ref = P.find((o) => o.n === "1h") || P[P.length - 1], c = H[ref.n].cierre, top = Math.min(...P.map((o) => o.c[4]));
    const money = (v) => "$" + fmt(v, 0), f = `600 10px ${FONT}`, ty = (height || 400) - 80;
    const lines = [`Rango probable · en ${ref.n}: ${money(c[0])}–${money(c[4])}`, "(8 de cada 10 veces el precio quedó dentro)"];
    const st = window.RT && RT.stats(); if (st && st.n) lines.push(`Aciertos del rango (últimas ${st.n}): ${st.k}/${st.n}`);
    lines.push("Línea punteada = centro estadístico, no dirección");
    lines.forEach((t, k) => { ctx.font = f; const w = ctx.measureText(t).width + 10; pill(ctx, Math.max(2, width - w - 4), ty + k * 17, t, k === 0 ? "rgba(32,48,86,.94)" : "rgba(32,38,52,.88)", k === 0 ? "#cfe0ff" : "#a9b4c8", f); });
    ctx.restore();
    if (!pred.on) return;
    const T = {}; for (const name of ["4h", "24h"]) for (const [k, v] of Object.entries((H[name] && H[name].toque) || {})) (T[v.precio] = T[v.precio] || { k, p: {}, n: H[name].n_cal }).p[name] = v.prob;
    const x4 = Math.min(width, ts.logicalToCoordinate(i0 + 14400 / tf) ?? width);
    for (const [price, t] of Object.entries(T)) {
      const yy = y(+price); if (yy == null) continue;
      ctx.save(); ctx.setLineDash([2, 3]); ctx.strokeStyle = "rgba(245,184,11,.6)"; ctx.beginPath(); ctx.moveTo(x0, yy); ctx.lineTo(x4, yy); ctx.stroke(); ctx.restore();
      const pc = (v) => v == null ? "—" : `${Math.round(v * 100)} %`;
      const txt = `Prob. de tocar ${fmt(+price, 0)} en 4h: ${pc(t.p["4h"])} · 24h: ${pc(t.p["24h"])} (calibrado, n=${t.n})`, f2 = `600 10px ${FONT}`;
      ctx.font = f2; const w = ctx.measureText(txt).width + 10;
      pill(ctx, Math.max(2, Math.min(x4 + 4, width - w - 2)), yy, txt, "rgba(32,38,52,.92)", "#f5d36b", f2);
    }
  }
}

/* ---------- soportes/resistencias intradía (snapshot.micro): cajas horizontales, solo en 1m y 5m; la lista ya viene filtrada (microShown, app.js) ---------- */
const NIVEL_TXT = { 1: "fuerte", 2: "medio", 3: "menor" };
class MicroZones extends Prim {
  constructor() { super("bottom"); this.zones = []; this.rects = []; }
  /* jerarquía: nivel 1 fuerte (confluencia alta o nivel clave) · 2 medio · 3 menor; el nivel viene del servidor (micro_levels.nivel_de), no es probabilidad */
  nivel(z, star) { return star ? 1 : z.nivel || (z.fuerza >= 0.7 ? 1 : z.fuerza >= 0.5 ? 2 : 3); }
  draw(ctx, { width }) {
    this.rects = [];
    const k = LY.get("key") && state.snap?.contexto?.nivel_clave, f = (v) => Math.round(v).toLocaleString("en-US"), placed = [];
    const isStar = (z) => !!(k && k.precio >= z.desde && k.precio <= z.hasta);
    const rows = this.zones.map((z) => { const star = isStar(z); return { z, star, n: this.nivel(z, star), y1: candles.priceToCoordinate(z.hasta), y2: candles.priceToCoordinate(z.desde) }; }).filter((r) => r.y1 != null && r.y2 != null);
    for (const { z, star, n, y1, y2 } of rows) {
      const c = z.tipo === "soporte" ? COL.buy : COL.sell, h = Math.max(3, y2 - y1), kb = n === 1 ? 0.12 : n === 2 ? 0.04 : 0;
      ctx.fillStyle = `rgba(${c},${0.03 + 0.1 * z.fuerza + kb})`; ctx.fillRect(0, y1, width, h);   // opacidad = confluencia (no probabilidad de rebote)
      ctx.strokeStyle = `rgba(${c},${n === 1 ? 0.95 : n === 2 ? 0.6 : 0.35})`; ctx.lineWidth = n === 1 ? 3 : n === 2 ? 1.5 : 1;
      ctx.setLineDash(z.roto ? [4, 3] : n === 3 ? [2, 3] : []);
      ctx.strokeRect(0, y1, width, h); ctx.setLineDash([]);
      this.rects.push({ y1, y2: y1 + h, tip: `${z.tipo === "soporte" ? "Soporte" : "Resistencia"} ${NIVEL_TXT[n]} (nivel ${n}) ${f(z.desde)}–${f(z.hasta)}${star ? " · nivel clave" : ""} · ${(z.razones || []).slice(0, 4).join(" + ")}${z.toques ? " · ×" + z.toques + " toques" : ""}${z.roto ? " · roto" : ""}` });
    }
    rows.sort((a, b) => a.n - b.n || b.z.fuerza - a.z.fuerza);   // etiqueta corta; si dos quedan a < 14 px se oculta la del nivel menor
    ctx.textBaseline = "middle"; ctx.textAlign = "left";
    for (const { z, star, n, y1, y2 } of rows) {
      const ym = (y1 + Math.max(y2, y1 + 3)) / 2; if (placed.some((p) => Math.abs(p - ym) < 14)) continue; placed.push(ym);
      const c = z.tipo === "soporte" ? COL.buy : COL.sell, sr = z.tipo === "soporte" ? "S" : "R";
      const txt = `${n === 1 ? "★ " : ""}${sr}${n} ${NIVEL_TXT[n]} ${f(z.desde)}–${f(z.hasta)}${z.roto ? " (roto)" : ""}`;
      ctx.font = `${n === 1 ? 700 : 600} ${n === 3 ? 9 : 10}px ${FONT}`;
      ctx.fillStyle = "rgba(20,24,32,.7)"; ctx.fillRect(3, ym - 7, ctx.measureText(txt).width + 6, 14);   // fondo: que la cuadrícula no tache el texto
      ctx.fillStyle = `rgba(${c},${n === 3 ? 0.7 : 0.98})`; ctx.fillText(txt, 6, ym);
    }
  }
}

/* ---------- líneas horizontales con etiqueta corta a la derecha; prioridad (pr) y anti-solape: si dos etiquetas quedan a < 14 px se oculta la de menor prioridad ---------- */
class LevelLines extends Prim {
  constructor() { super("normal"); this.items = []; this.rects = []; }
  draw(ctx, { width, height }) {
    this.rects = [];
    const L = this.items.map((o) => ({ ...o, y: candles.priceToCoordinate(o.price) })).filter((o) => o.y != null && o.y > -4 && o.y < height + 4).sort((a, b) => b.pr - a.pr);
    const kept = []; for (const o of L) if (!kept.some((k) => Math.abs(k.y - o.y) < 2)) kept.push(o);   // misma altura: se dibuja solo una
    for (const o of kept) {
      ctx.save(); ctx.setLineDash(o.dash || []); ctx.strokeStyle = o.color; ctx.lineWidth = o.w || 1; ctx.beginPath(); ctx.moveTo(0, o.y); ctx.lineTo(width, o.y); ctx.stroke(); ctx.restore();
      this.rects.push({ y: o.y, tip: o.tip });
    }
    const placed = [];
    for (const o of kept) {
      if (!o.label || placed.some((y) => Math.abs(y - o.y) < 14)) continue; placed.push(o.y);
      pill(ctx, width - 4, o.y, o.label, "rgba(20,24,32,.82)", o.color.replace(/,\s*[\d.]+\)$/, ",1)"), `600 10px ${FONT}`, "right");
    }
  }
}
