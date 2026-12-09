/* BTC Intelligence — cliente. Sin frameworks: WebSocket + Lightweight Charts (Apache-2.0) + canvas. */
"use strict";
const $ = (id) => document.getElementById(id);
const LC = window.LightweightCharts;
const TF_MS = { "5s": 5e3, "15s": 15e3, "1m": 6e4, "5m": 3e5, "15m": 9e5, "1h": 36e5, "4h": 144e5, "1d": 864e5 };
const TZ = -new Date().getTimezoneOffset() * 60; // las gráficas muestran hora local
const C = { up: "#16c784", down: "#f0465a", warn: "#f5b80b", muted: "#8a93a3", line: "#262c36" };
const state = { tf: "5m", times: [], advice: null, expert: localStorage.getItem("expert") === "1", lastBar: null, cvdBase: 0, ema9: null, ema21: null, vw: { day: null, pv: 0, vv: 0 },
  priceLines: [], markers: [], heat: [], lastPrice: null, snap: null, open24: null, alertsSeen: new Set() };

// Intl.NumberFormat cacheado por decimales (toLocaleString en cada llamada era el mayor costo de CPU).
const NF = {};
const fmt = (x, d = 1) => (x == null || isNaN(x)) ? "—" : (NF[d] || (NF[d] = new Intl.NumberFormat("es-MX", { minimumFractionDigits: d, maximumFractionDigits: d }))).format(x);
const usd = (x) => x == null ? "—" : x >= 1e9 ? `$${(x / 1e9).toFixed(2)} B` : x >= 1e6 ? `$${(x / 1e6).toFixed(2)} M` : x >= 1e3 ? `$${(x / 1e3).toFixed(0)} K` : `$${x.toFixed(0)}`;
const p2 = (n) => (n < 10 ? "0" : "") + n;
const hhmmss = (t) => { const d = new Date(t); return `${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}`; };
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
// Asignar el mismo HTML no hace nada (evita reconstruir nodos y layout en cada snapshot).
(() => {
  const d = Object.getOwnPropertyDescriptor(Element.prototype, "innerHTML");
  Object.defineProperty(Element.prototype, "innerHTML", { configurable: true, get: d.get, set(v) { if (this._h === v) return; this._h = v; this._m = null; d.set.call(this, v); } });
})();
const tpl = document.createElement("template");
// Lista con nodos reutilizados: solo se crean/mueven/borran las filas cuyo HTML cambió.
function patchList(el, htmls, empty) {
  if (!htmls.length) { el.innerHTML = empty; return; }
  if (!el._m) { el.textContent = ""; el._m = new Map(); }
  const old = el._m, nm = new Map(), seen = new Map();
  let ref = el.firstChild;
  for (const h of htmls) {
    const n0 = seen.get(h) || 0; seen.set(h, n0 + 1);
    const k = n0 ? h + "\u0000" + n0 : h;
    let n = old.get(k);
    if (n) old.delete(k); else { tpl.innerHTML = h; n = tpl.content.firstElementChild; }
    nm.set(k, n);
    if (n === ref) ref = ref.nextSibling; else el.insertBefore(n, ref);
  }
  old.forEach((n) => n.remove());
  el._m = nm; el._h = undefined;
}
const ct = (tms) => Math.floor(tms / 1000) + TZ;
// Bus mínimo para los módulos de web/js/*.js (herramientas de la gráfica): app.js emite, los módulos escuchan.
const bus = { h: {}, on(n, f) { (this.h[n] || (this.h[n] = [])).push(f); }, emit(n, a) { for (const f of this.h[n] || []) { try { f(a); } catch (e) { console.error(e); } } } };

/* ---------------- gráfica de velas + CVD ---------------- */
const chart = LC.createChart($("chart"), {
  autoSize: true,
  layout: { background: { color: "#141820" }, textColor: C.muted, fontSize: 11, panes: { separatorColor: C.line } },
  grid: { vertLines: { color: "#1b2029" }, horzLines: { color: "#1b2029" } },
  rightPriceScale: { borderColor: C.line }, timeScale: { borderColor: C.line, timeVisible: true, secondsVisible: true, rightOffset: 6 },
  crosshair: { mode: 0 },
});
const candles = chart.addSeries(LC.CandlestickSeries, { upColor: C.up, downColor: C.down, borderVisible: false, wickUpColor: C.up, wickDownColor: C.down });
const volume = chart.addSeries(LC.HistogramSeries, { priceFormat: { type: "volume" }, priceScaleId: "vol", lastValueVisible: false, priceLineVisible: false });
chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } });
const lineOpts = (color) => ({ color, lineWidth: 1, lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false });
const vwapS = chart.addSeries(LC.LineSeries, lineOpts("#c792ea"));
const ema9S = chart.addSeries(LC.LineSeries, lineOpts("#4c8dff"));
const ema21S = chart.addSeries(LC.LineSeries, lineOpts("#f5b80b"));
let cvdS = null;   // panel CVD: solo en modo experto (se crea/elimina para no dejar un panel vacío)
function ensureCvd(on) {
  if (on && !cvdS) {
    cvdS = chart.addSeries(LC.LineSeries, { color: "#5ad8e6", lineWidth: 2, priceLineVisible: false, title: "CVD" }, chart.panes().length);
    cvdS.setData(state.cvdData || []);
  } else if (!on && cvdS) { chart.removeSeries(cvdS); cvdS = null; }
  bus.emit("panes");
}
const markersApi = LC.createSeriesMarkers ? LC.createSeriesMarkers(candles, []) : null;

function volBar(b) { return { time: ct(b.t), value: b.v, color: (2 * b.bv - b.v) >= 0 ? "rgba(22,199,132,.45)" : "rgba(240,70,90,.45)" }; }
function candle(b) { return { time: ct(b.t), open: b.o, high: b.h, low: b.l, close: b.c }; }

function emaStep(prev, x, n) { const a = 2 / (n + 1); return prev == null ? x : a * x + (1 - a) * prev; }

let loadSeq = 0;
// opts.keep: resincroniza sin mover la vista si el usuario se desplazó hacia atrás (si está en tiempo real, sigue el auto-scroll).
async function loadChart(tf, opts = {}) {
  const seq = ++loadSeq, tfChanged = tf !== state.tf;
  state.tf = tf;
  if (tfChanged) { state.lastBar = null; state.loading = true; }   // ignora velas "live" de otra temporalidad hasta cargar
  let rows;
  try { rows = await (await fetch(`/api/candles?tf=${tf}&limit=1000`)).json(); }
  catch (e) { if (seq === loadSeq) state.loading = false; return; }
  if (seq !== loadSeq) return;   // llegó una carga más nueva
  state.loading = false;
  if (!rows.length) return;
  const ts = chart.timeScale();
  let atRT = true, vis = null;
  if (opts.keep) {
    try { const sp = ts.scrollPosition(); atRT = sp == null || sp > -1; vis = ts.getVisibleRange(); } catch (e) { /* */ }
  }
  const cd = [], vd = [], cvd = [], e9 = [], e21 = [], vw = [];
  let cum = 0, a9 = null, a21 = null, day = null, pv = 0, vv = 0;
  for (let i = 0; i < rows.length; i++) {
    const b = rows[i], last = i === rows.length - 1;
    cd.push(candle(b)); vd.push(volBar(b));
    const d = 2 * b.bv - b.v;
    cvd.push({ time: ct(b.t), value: cum + d });
    const tp = (b.h + b.l + b.c) / 3, dd = Math.floor(b.t / 864e5);
    if (dd !== day) { day = dd; pv = 0; vv = 0; }
    if (!last) {  // la última vela está abierta: sus acumuladores se actualizan en vivo
      cum += d; a9 = emaStep(a9, b.c, 9); a21 = emaStep(a21, b.c, 21); pv += tp * b.v; vv += b.v;
      e9.push({ time: ct(b.t), value: a9 }); e21.push({ time: ct(b.t), value: a21 });
      vw.push({ time: ct(b.t), value: vv ? pv / vv : tp });
    }
  }
  state.cvdBase = cum; state.ema9 = a9; state.ema21 = a21; state.vw = { day, pv, vv };
  state.lastBar = rows[rows.length - 1];
  state.cvdData = cvd; state.times = cd.map((x) => x.time);
  candles.setData(cd); volume.setData(vd); if (cvdS) cvdS.setData(cvd); ema9S.setData(e9); ema21S.setData(e21); vwapS.setData(vw);
  updateLiveIndicators(state.lastBar);
  refreshMarkers();
  if (pred.data) drawPred();
  if (opts.keep && !atRT && vis) { try { ts.setVisibleRange(vis); } catch (e) { /* */ } }
  else ts.scrollToRealTime();
  bus.emit("loaded", { tfChanged });
}

function updateLiveIndicators(b) {
  const t = ct(b.t), tp = (b.h + b.l + b.c) / 3;
  const cv = { time: t, value: state.cvdBase + (2 * b.bv - b.v) };
  const cd = state.cvdData; if (cd) { if (cd.length && cd[cd.length - 1].time === t) cd[cd.length - 1] = cv; else cd.push(cv); }
  if (cvdS) cvdS.update(cv);
  ema9S.update({ time: t, value: emaStep(state.ema9, b.c, 9) });
  ema21S.update({ time: t, value: emaStep(state.ema21, b.c, 21) });
  const vv = state.vw.vv + b.v;
  vwapS.update({ time: t, value: vv ? (state.vw.pv + tp * b.v) / vv : tp });
}

function onLiveBar(b) {
  if (!b || state.loading) return;
  const lb = state.lastBar;
  if (lb && b.t < lb.t) return;
  if (lb && b.t > lb.t) {   // cerró la vela anterior: consolidar acumuladores
    state.cvdBase += 2 * lb.bv - lb.v;
    state.ema9 = emaStep(state.ema9, lb.c, 9); state.ema21 = emaStep(state.ema21, lb.c, 21);
    const dd = Math.floor(b.t / 864e5);
    if (dd !== state.vw.day) state.vw = { day: dd, pv: 0, vv: 0 };
    else { state.vw.pv += (lb.h + lb.l + lb.c) / 3 * lb.v; state.vw.vv += lb.v; }
  }
  state.lastBar = b;
  try {
    candles.update(candle(b)); volume.update(volBar(b)); updateLiveIndicators(b);
    const tt = ct(b.t), T = state.times; if (!T.length || T[T.length - 1] < tt) { T.push(tt); bus.emit("newbar"); }
  } catch (e) { loadChart(state.tf, { keep: true }); }
}

function setLevels(sig) {
  state.priceLines.forEach((l) => candles.removePriceLine(l));
  state.priceLines = [];
  const add = (price, color, title, style = 2, w = 1) => price && state.priceLines.push(candles.createPriceLine({ price, color, lineWidth: w, lineStyle: style, axisLabelVisible: true, title }));
  const p = state.advice && state.advice.plan;
  if (p && ["LONG", "SHORT", "VIGILAR"].includes(state.advice.action)) {
    const tent = state.advice.action === "VIGILAR" ? " (posible)" : "";
    add(p.entry, "#e8ebf0", "entrada" + tent, 0, 1);
    add(p.stop, C.down, "stop" + tent, 0, 2);
    add(p.tp1, C.up, "objetivo 1", 2, 1);
    add(p.tp2, C.up, "objetivo 2", 0, 2);
  }
  if (!state.expert || !sig || !sig.levels) return;
  sig.levels.supports.slice(0, 2).forEach((x) => add(x, "rgba(22,199,132,.45)", "S"));
  sig.levels.resistances.slice(0, 2).forEach((x) => add(x, "rgba(240,70,90,.45)", "R"));
}

/* ---- niveles clave (snapshot.contexto.niveles): solo modo experto, interruptor persistente (apagado por defecto) ---- */
state.showLvl = localStorage.getItem("showLvl") === "1";
const lvlLines = new Map();
const LVL_COL = { poc: "rgba(245,184,11,.55)", vah: "rgba(110,168,255,.45)", val: "rgba(110,168,255,.45)", vwap: "rgba(180,120,255,.55)", high: "rgba(138,147,163,.5)", low: "rgba(138,147,163,.5)" };
function syncLevelLines() {
  const want = new Map();
  const list = (state.expert && state.showLvl && state.snap?.contexto?.niveles) || [];
  for (const x of list) want.set(`${x.price}|${x.label}`, x);
  for (const [k, pl] of lvlLines) if (!want.has(k)) { try { candles.removePriceLine(pl); } catch (e) { /* */ } lvlLines.delete(k); }
  for (const [k, x] of want) if (!lvlLines.has(k)) lvlLines.set(k, candles.createPriceLine({ price: x.price, color: LVL_COL[x.kind] || "rgba(138,147,163,.35)", lineWidth: 1, lineStyle: 1, axisLabelVisible: false, title: String(x.label).slice(0, 18) }));
}
function paintLvlToggle() { const b = $("lvlToggle"); b.setAttribute("aria-pressed", state.showLvl ? "true" : "false"); b.style.opacity = state.showLvl ? "1" : ".5"; }
$("lvlToggle").onclick = () => { state.showLvl = !state.showLvl; localStorage.setItem("showLvl", state.showLvl ? "1" : "0"); paintLvlToggle(); syncLevelLines(); };
paintLvlToggle();

/* ---- mi operación real (snapshot.account.lines): entrada, stop, objetivo, liquidación; interruptor persistente ---- */
const POS_STYLE = { entrada: ["#6ea8ff", 2, 1], stop: [C.down, 0, 2], objetivo: [C.up, 0, 1], liquidacion: ["#ff8c1a", 2, 1] };
const posLines = new Map();   // clave "kind|precio|label" -> priceLine
state.showPos = localStorage.getItem("showPos") !== "0";
function syncPosLines(lines) {
  state.posData = lines = lines || state.posData || [];
  const want = new Map();
  if (state.showPos) for (const l of lines) { const st = POS_STYLE[l.kind]; if (st && l.price > 0) want.set(`${l.kind}|${l.price}|${l.label}`, [l, st]); }
  for (const [k, pl] of posLines) if (!want.has(k)) { try { candles.removePriceLine(pl); } catch (e) { /* */ } posLines.delete(k); }
  for (const [k, [l, st]] of want) if (!posLines.has(k)) posLines.set(k, candles.createPriceLine({ price: l.price, color: st[0], lineStyle: st[1], lineWidth: st[2], axisLabelVisible: true, title: String(l.label || l.kind).slice(0, 22) }));
}
function paintPosToggle() { document.querySelectorAll(".posToggle").forEach((b) => { b.setAttribute("aria-pressed", state.showPos ? "true" : "false"); b.style.opacity = state.showPos ? "1" : ".5"; }); }
document.querySelectorAll(".posToggle").forEach((b) => { b.onclick = () => { state.showPos = !state.showPos; localStorage.setItem("showPos", state.showPos ? "1" : "0"); paintPosToggle(); syncPosLines(); }; });
paintPosToggle();

function refreshMarkers() {
  if (!markersApi || !state.lastBar) return;
  const tf = TF_MS[state.tf];
  const ms = state.markers.filter((a) => a.dir !== 0 && (state.expert || a.type === "asistente")).map((a) => ({
    time: ct(a.t - (a.t % tf)), position: a.dir > 0 ? "belowBar" : "aboveBar", color: a.dir > 0 ? C.up : C.down,
    shape: a.dir > 0 ? "arrowUp" : "arrowDown", text: a.type === "asistente" ? (a.dir > 0 ? "LONG" : "SHORT") : a.horizon || "",
  })).sort((x, y) => x.time - y.time);
  markersApi.setMarkers(ms);
}

$("tfs").addEventListener("click", (e) => {
  const tf = e.target.dataset.tf; if (!tf) return;
  [...$("tfs").children].forEach((b) => b.classList.toggle("on", b === e.target));
  loadChart(tf);
});

/* ---------------- mapa de liquidez (estilo Bookmap) ---------------- */
const HEAT_COLS = 600;
const LUT = (() => {  // negro → azul → cian → amarillo → rojo
  const stops = [[0, [6, 8, 11]], [0.25, [18, 40, 110]], [0.5, [20, 150, 190]], [0.75, [245, 200, 40]], [1, [255, 70, 50]]];
  const out = new Uint8ClampedArray(256 * 3);
  for (let i = 0; i < 256; i++) {
    const x = i / 255; let k = 0; while (k < stops.length - 2 && x > stops[k + 1][0]) k++;
    const [x0, c0] = stops[k], [x1, c1] = stops[k + 1], f = (x - x0) / (x1 - x0);
    for (let j = 0; j < 3; j++) out[i * 3 + j] = c0[j] + (c1[j] - c0[j]) * f;
  }
  return out;
})();
const heatCanvas = $("heat"), hctx = heatCanvas.getContext("2d");
// Imagen del mapa (HEAT_COLS × nb px, independiente del tamaño de pantalla y del devicePixelRatio): se desplaza 1 px por snapshot
// y solo se pinta la columna nueva; reconstrucción completa solo si cambia la rejilla o cada HEAT_REBUILD columnas (reescala el color).
const HEAT_REBUILD = 40, DPR_MAX = 2;
const off = document.createElement("canvas"), octx = off.getContext("2d", { willReadFrequently: false });
const H = { nb: 0, step: 0, lo: 0, lref: 1, since: 0, img: null, col: null, ok: false };
function heatColor(v) { return Math.min(255, Math.floor(255 * Math.log1p(v) / H.lref * 0.85)); }
function heatRebuild() {
  const cols = state.heat, last = cols[cols.length - 1], nb = last.bids.length;
  const sample = [];
  for (let k = Math.max(0, cols.length - 60); k < cols.length; k++) for (let i = 0; i < nb; i++) { const v = cols[k].bids[i] + cols[k].asks[i]; if (v > 0) sample.push(v); }
  sample.sort((a, b) => a - b);
  H.lref = Math.log1p(sample.length ? sample[Math.floor(sample.length * 0.97)] : 1);
  if (off.width !== HEAT_COLS || off.height !== nb) { off.width = HEAT_COLS; off.height = nb; }
  if (!H.img || H.img.height !== nb) { H.img = octx.createImageData(HEAT_COLS, nb); H.col = octx.createImageData(1, nb); }
  const d = H.img.data, x0 = HEAT_COLS - cols.length;
  for (let p = 0; p < d.length; p += 4) { d[p] = 6; d[p + 1] = 8; d[p + 2] = 11; d[p + 3] = 255; }
  for (let k = 0; k < cols.length; k++) {
    const col = cols[k], shift = Math.round((col.lo - last.lo) / last.step);
    for (let i = 0; i < nb; i++) {
      const row = i + shift; if (row < 0 || row >= nb) continue;
      const c = heatColor(col.bids[i] + col.asks[i]), p = ((nb - 1 - row) * HEAT_COLS + x0 + k) * 4;
      d[p] = LUT[c * 3]; d[p + 1] = LUT[c * 3 + 1]; d[p + 2] = LUT[c * 3 + 2];
    }
  }
  octx.putImageData(H.img, 0, 0);
  H.nb = nb; H.step = last.step; H.lo = last.lo; H.since = 0; H.ok = true;
}
// Añade una columna (ya empujada a state.heat) a la imagen: desplazamiento + 1 columna.
function heatPush() {
  const cols = state.heat, last = cols[cols.length - 1], nb = last.bids.length;
  const dr = Math.round((last.lo - H.lo) / last.step);   // filas que se movió la ventana de precios
  if (!H.ok || nb !== H.nb || last.step !== H.step || ++H.since >= HEAT_REBUILD || Math.abs(dr) >= nb) { heatRebuild(); return; }
  octx.globalCompositeOperation = "copy";
  octx.drawImage(off, 0, 0, HEAT_COLS, nb, -1, dr, HEAT_COLS, nb);
  octx.globalCompositeOperation = "source-over";
  octx.fillStyle = "#06080b";
  if (dr > 0) octx.fillRect(0, 0, HEAT_COLS, dr); else if (dr < 0) octx.fillRect(0, nb + dr, HEAT_COLS, -dr);
  const d = H.col.data;
  for (let i = 0; i < nb; i++) {
    const c = heatColor(last.bids[i] + last.asks[i]), p = (nb - 1 - i) * 4;
    d[p] = LUT[c * 3]; d[p + 1] = LUT[c * 3 + 1]; d[p + 2] = LUT[c * 3 + 2]; d[p + 3] = 255;
  }
  octx.putImageData(H.col, HEAT_COLS - 1, 0);
  H.lo = last.lo;
}

function drawHeat() {
  const cols = state.heat; if (!cols.length || document.hidden) return;
  const W = heatCanvas.clientWidth, Hh = heatCanvas.clientHeight; if (W < 10 || Hh < 10) return;   // pestaña/tarjeta oculta
  if (!H.ok) heatRebuild();
  const last = cols[cols.length - 1], nb = H.nb, step = last.step, H_ = Hh;
  const dpr = Math.min(window.devicePixelRatio || 1, DPR_MAX);   // tope: memoria en iPad (lienzo ≈ W·H·dpr²·4 B)
  if (heatCanvas.width !== Math.round(W * dpr) || heatCanvas.height !== Math.round(H_ * dpr)) { heatCanvas.width = Math.round(W * dpr); heatCanvas.height = Math.round(H_ * dpr); }
  const axisW = 64, plotW = W - axisW, curLo = last.lo, x0 = HEAT_COLS - cols.length;
  hctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  hctx.fillStyle = "#06080b"; hctx.fillRect(0, 0, W, H_);
  hctx.imageSmoothingEnabled = false;
  hctx.drawImage(off, 0, 0, HEAT_COLS, nb, 0, 0, plotW, H_);
  const yOf = (p) => H_ - ((p - curLo) / step) * (H_ / nb);
  const xOf = (k) => (x0 + k + 0.5) * plotW / HEAT_COLS;
  // traza del precio
  hctx.strokeStyle = "#ffffff"; hctx.lineWidth = 1.5; hctx.beginPath();
  cols.forEach((c, k) => { if (c.price) { const y = yOf(c.price); k ? hctx.lineTo(xOf(k), y) : hctx.moveTo(xOf(k), y); } });
  hctx.stroke();
  // operaciones grandes como burbujas
  const t0 = cols[0].t, tN = last.t, span = Math.max(1, tN - t0);
  for (const b of (state.snap?.big_trades || [])) {
    if (b.t < t0) continue;
    const x = (x0 + (b.t - t0) / span * (cols.length - 1) + 0.5) * plotW / HEAT_COLS, y = yOf(b.price);
    const r = Math.min(16, 3 + Math.sqrt(b.usd / 1e5));
    hctx.beginPath(); hctx.arc(x, y, r, 0, 7);
    hctx.fillStyle = b.sell ? "rgba(240,70,90,.55)" : "rgba(22,199,132,.55)"; hctx.fill();
    hctx.strokeStyle = b.sell ? C.down : C.up; hctx.lineWidth = 1; hctx.stroke();
  }
  // eje de precios
  hctx.fillStyle = "#0e1116"; hctx.fillRect(plotW, 0, axisW, H_);
  hctx.fillStyle = C.muted; hctx.font = "10px -apple-system,Segoe UI,sans-serif"; hctx.textBaseline = "middle";
  const every = Math.max(1, Math.round(nb / 10));
  for (let i = 0; i <= nb; i += every) { const p = curLo + i * step; hctx.fillText(fmt(p, 0), plotW + 6, yOf(p)); }
  if (last.price) {
    const y = yOf(last.price); hctx.fillStyle = C.warn; hctx.fillRect(plotW, y - 8, axisW, 16);
    hctx.fillStyle = "#111"; hctx.fillText(fmt(last.price, 1), plotW + 4, y);
  }
}

/* ---------------- paneles ---------------- */
const PHASE = { en_curso: "Movimiento en curso", anticipacion: "Anticipación", formandose: "Formándose", neutral: "Neutral", calentando: "Calentando…" };
const KIND = { anticipa: "anticipa", confirma: "confirma", contexto: "contexto" };

function renderSignals(sigs) {
  const order = ["30s", "1m", "5m", "15m", "1h", "4h", "1d"];
  $("signals").innerHTML = order.map((h) => {
    const s = sigs[h]; if (!s) return "";
    const col = s.bias === "alcista" ? C.up : s.bias === "bajista" ? C.down : C.warn;
    const li = (arr, cls) => arr.map((e) => `<li class="${cls}">${esc(e.text)}<span class="kind">${KIND[e.kind] || ""}</span></li>`).join("");
    const cal = s.calibrated ? `Histórico fuera de muestra: acierto de dirección ${(s.calibrated.hit * 100).toFixed(0)}% (IC95 ${(s.calibrated.ci_lo * 100).toFixed(0)}–${(s.calibrated.ci_hi * 100).toFixed(0)}%, n=${s.calibrated.n})`
      : "Sin probabilidad: aún no hay calibración histórica suficiente para este horizonte.";
    return `<div class="sig ${s.bias}">
      <div class="sig-h"><span class="hz">${h}</span><span class="chip ${s.bias}">${s.bias}</span><b class="num">${s.intensity}</b><span class="muted">/100</span>
      <span class="phase ${s.phase}">${PHASE[s.phase] || s.phase}</span></div>
      <div class="meter"><i style="width:${s.intensity}%;background:${col}"></i></div>
      <p class="expl">${esc(s.explanation)}</p>
      ${s.phase === "calentando" ? "" : `<details ${h === "1m" || h === "5m" ? "open" : ""}><summary>Evidencias (${s.pro.length} a favor · ${s.contra.length} en contra · ${s.context.length} contexto)</summary>
        <ul class="ev">${li(s.pro, "p")}${li(s.contra, "c")}${li(s.context, "x")}</ul>
        <div class="levels"><span>Soportes: <b>${s.levels.supports.map((x) => fmt(x, 0)).join(" · ") || "—"}</b></span>
        <span>Resistencias: <b>${s.levels.resistances.map((x) => fmt(x, 0)).join(" · ") || "—"}</b></span>
        <span>Stop orientativo: <b>${fmt(s.stop, 0)}</b></span><span>Invalidación: <b>${fmt(s.invalidation, 0)}</b></span>
        <span>ATR (${h}): <b>${fmt(s.atr, 1)}</b> (${fmt(s.atr_pct, 3)}%)</span><span>Recorrido: <b>${fmt(s.moved_atr, 2)} ATR</b></span></div>
        <div class="cal">${cal}</div></details>`}
    </div>`;
  }).join("");
}

function renderPressure(p) {
  const bar = (k, label) => {
    const x = p[k]; const b = Math.round(x.ratio * 100);
    return `<div class="pbar"><div class="lab"><span>${label} · compras ${usd(x.buy_usd)}</span><span>ventas ${usd(x.sell_usd)}</span></div>
      <div class="bar"><div class="b" style="width:${b}%"></div><div class="s" style="width:${100 - b}%"></div></div>
      <div class="lab"><span style="color:${C.up}">${b}%</span><span style="color:${C.down}">${100 - b}%</span></div></div>`;
  };
  $("pressure").innerHTML = bar("30s", "Últimos 30 s") + bar("5m", "Últimos 5 min");
}

function renderVol(v) {
  $("vol").innerHTML = Object.entries(v).map(([k, x]) => `<div class="vbox"><h4>${k} · ATR</h4><div class="v">${fmt(x.atr, 1)} <small class="muted">${fmt(x.atr_pct, 3)}%</small></div>
    <div class="muted" style="font-size:11px">Vol. realizada anual: ${fmt(x.rv_annual_pct, 1)}%</div>
    <div class="gauge" title="Percentil del ancho de bandas (bajo = comprimida)"><i style="left:${Math.round((x.bbw_pctile || 0) * 100)}%"></i></div>
    <div class="muted" style="font-size:10px;margin-top:3px">${x.bbw_pctile < 0.1 ? "Comprimida: posible movimiento fuerte" : x.bbw_pctile > 0.9 ? "Expandida: mercado agitado" : "Normal"}</div></div>`).join("") || `<div class="empty">Reuniendo datos…</div>`;
}

function renderExtras(x) {
  const el = $("extras"); if (!el) return;
  if (!x || !x.last) { el.innerHTML = `<div class="empty">Sin datos de contexto.</div>`; return; }
  const L = x.last, n = (v, d = 2) => (v == null ? "–" : Number(v).toFixed(d)), p = (v) => (v == null ? "–" : `${(v * 100).toFixed(0)}%`);
  const rows = [["Largos/cortos (cuentas)", n(L.ls_global)], ["Largos/cortos (top, posición)", n(L.ls_top)],
    ["Taker compra/venta (5 m)", n(L.taker_ratio)], ["Basis perpetuo", L.basis_rate == null ? "–" : `${(L.basis_rate * 100).toFixed(3)}%`],
    ["Prima Coinbase", L.cb_prem_bps == null ? "–" : `${n(L.cb_prem_bps, 1)} pb`],
    ["Flujo perp / spot (10 m)", `${p(x.cvd_10m.perp_ratio)} / ${p(x.cvd_10m.spot_ratio)}`],
    ["DVOL", x.dvol ? `${x.dvol.dvol} (${x.dvol.regimen})` : n(L.dvol, 1)]];
  const bad = Object.entries(x.salud || {}).filter(([, v]) => v !== "ok").map(([k]) => k.slice(2));
  el.innerHTML = rows.map(([a, b]) => `<div style="display:flex;justify-content:space-between"><span>${a}</span><b>${b}</b></div>`).join("")
    + (x.candidatas || []).map((e) => `<div>· ${e.text}</div>`).join("")
    + (bad.length ? `<div style="color:${C.down}">Sin datos: ${bad.join(", ")}</div>` : "");
}

function renderBook(bk, walls) {
  if (!bk.synced || !bk.bids.length) { $("book").innerHTML = `<div class="empty">Sincronizando libro…</div>`; $("book")._rows = null; return; }
  const asks = bk.asks.slice(0, 14).reverse(), bids = bk.bids.slice(0, 14);
  const mx = Math.max(...asks.map((x) => x[1]), ...bids.map((x) => x[1]));
  const wp = new Set(walls.map((w) => w.price));
  const el = $("book");
  if (!el._rows || el._rows.length !== asks.length + bids.length) {   // esqueleto una sola vez; luego solo se cambian textos/atributos
    const mk = (cls) => `<div class="row ${cls}"><span class="p"></span><span></span><span></span><i class="fill"></i></div>`;
    el.innerHTML = `<div class="row muted"><span>Precio</span><span>Cantidad</span><span>USD</span></div>` + asks.map(() => mk("ask")).join("") +
      `<div class="mid"><span></span> <small class="muted"></small></div>` + bids.map(() => mk("bid")).join("");
    el._rows = [...el.querySelectorAll(".row:not(.muted)")]; el._mid = el.querySelector(".mid");
    el._h = undefined; el._m = null;
  }
  const put = (n, t) => { if (n.textContent !== t) n.textContent = t; };
  const all = asks.concat(bids);
  el._rows.forEach((r, k) => {
    const x = all[k], side = k < asks.length ? "ask" : "bid", c = r.children;
    const cls = `row ${side}${wp.has(x[0]) ? " wall" : ""}`; if (r.className !== cls) r.className = cls;
    put(c[0], fmt(x[0], 1)); put(c[1], fmt(x[1], 3)); put(c[2], usd(x[0] * x[1]));
    c[3].style.width = (x[1] / mx * 100).toFixed(1) + "%";
  });
  put(el._mid.firstChild, fmt((bk.asks[0][0] + bk.bids[0][0]) / 2, 1)); put(el._mid.lastChild, `spread ${fmt(bk.asks[0][0] - bk.bids[0][0], 1)}`);
  const imb = (v) => v == null ? "—" : `<span style="color:${v > 0 ? C.up : C.down}">${v > 0 ? "+" : ""}${(v * 100).toFixed(0)}%</span>`;
  $("imb").innerHTML = `Desequilibrio ±0.1%: ${imb(bk.imb_01)} · ±0.5%: ${imb(bk.imb_05)}`;
  $("walls").innerHTML = walls.length ? "Muros: " + walls.sort((a, b) => b.usd - a.usd).slice(0, 6).map((w) => `<span class="tag ${w.side === "bid" ? "up" : "down"}">${w.side === "bid" ? "compra" : "venta"} ${fmt(w.price, 0)} · ${usd(w.usd)} · ${w.age_s}s</span>`).join(" ") : "Sin muros anormales cerca del precio.";
}

function renderLists(s) {
  $("bigThr").textContent = `umbral dinámico ≥ ${usd(s.big_threshold_usd)} (barridos agrupados)`;
  patchList($("big"), s.big_trades.slice().reverse().map((b) => `<div class="li ${b.sell ? "sell" : "buy"}"><span class="t">${hhmmss(b.t)}</span>
    <span class="s">${b.sell ? "VENTA agresiva" : "COMPRA agresiva"} ${usd(b.usd)}${b.fills > 1 ? ` <small class="muted">(${b.fills} ejecuciones)</small>` : ""}</span><span class="num">${fmt(b.price, 1)}</span></div>`), `<div class="empty">Sin operaciones grandes recientes.</div>`);
  patchList($("liqs"), s.liquidations.slice().reverse().map((x) => `<div class="li ${x.side === "SELL" ? "sell" : "buy"}"><span class="t">${hhmmss(x.t)}</span>
    <span class="s">${x.side === "SELL" ? "Largo liquidado" : "Corto liquidado"} ${usd(x.usd)} <small class="muted">${esc(x.venue || "")}</small></span><span class="num">${fmt(x.price, 1)}</span></div>`), `<div class="empty">Sin liquidaciones recientes.</div>`);
  patchList($("liqEvents"), (s.liq_events || []).slice().reverse().map((e) => `<div class="li"><span class="t">${hhmmss(e.t)}</span>
    <span>${e.type === "aparece" ? "Aparece" : e.type === "consumido" ? "Consumido" : "Retirado"} muro de ${e.side === "bid" ? "compra" : "venta"} ${fmt(e.price, 0)} (${usd(e.usd)})${e.spoof_like ? ' <span class="tag neu">compatible con spoofing</span>' : ""}</span><span></span></div>`), `<div class="empty">Sin cambios relevantes de liquidez.</div>`);
  const p = s.paper;
  $("paper").innerHTML = !p || !p.n ? `<div class="empty">Sin operaciones simuladas cerradas todavía${p && p.open ? ` (${p.open} abiertas)` : ""}.</div>` :
    `<div class="pstats"><div class="vbox"><h4>Operaciones</h4><div class="v">${p.n}</div></div><div class="vbox"><h4>Acierto</h4><div class="v">${(p.win_rate * 100).toFixed(0)}%</div></div>
    <div class="vbox"><h4>Neto total</h4><div class="v" style="color:${p.total_bps >= 0 ? C.up : C.down}">${fmt(p.total_bps, 1)} bps</div></div>
    <div class="vbox"><h4>Promedio</h4><div class="v">${fmt(p.avg_bps, 2)} bps</div></div><div class="vbox"><h4>Drawdown máx.</h4><div class="v">${fmt(p.max_dd_bps, 1)} bps</div></div>
    <div class="vbox"><h4>Abiertas</h4><div class="v">${p.open}</div></div></div>`;
}

function renderHeader(s) {
  $("simBanner").hidden = s.mode !== "sim";
  const f = s.funding || {};
  $("funding").innerHTML = f.rate != null ? `<span style="color:${f.rate > 0.0003 ? C.down : f.rate < -0.0003 ? C.up : "inherit"}">${(f.rate * 100).toFixed(4)}%</span>` : "—";
  $("oi").textContent = s.oi ? `${fmt(s.oi, 0)} BTC` : "—";
  $("bookState").innerHTML = s.book.synced ? `<span style="color:${C.up}">sincronizado</span>` : `<span style="color:${C.warn}">sincronizando</span>`;
  const fresh = s.feeds.filter((x) => /mercado/.test(x.name));
  const okLive = fresh.some((x) => x.connected && x.age_ms != null && x.age_ms < 10000) && s.book.synced;
  $("live").innerHTML = `<i class="dot ${okLive ? "ok" : "bad"}"></i><span>${okLive ? (s.mode === "sim" ? "Simulador" : "En vivo") : "Datos con retraso"}</span>`;
  $("feeds").innerHTML = s.feeds.map((x) => {
    const cls = !x.connected ? "bad" : x.age_ms == null || x.age_ms > 15000 ? "bad" : x.age_ms > 3000 ? "slow" : "ok";
    const age = x.age_ms == null ? "sin datos" : x.age_ms < 1000 ? `${x.age_ms} ms` : `${(x.age_ms / 1000).toFixed(0)} s`;
    return `<span class="feed" title="${esc(x.error || "")} · reconexiones: ${x.reconnects}"><i class="dot ${cls}"></i>${esc(x.name)} · ${age}</span>`;
  }).join("");
}

// Precio de cabecera: nodo de texto único, número animado (rAF, sin layout: ancho fijo con tabular-nums), color por tick, título ≤ 1/s.
const priceEl = $("price"), priceTxt = document.createTextNode("—");
priceEl.textContent = ""; priceEl.appendChild(priceTxt);
const PA = { shown: null, target: null, raf: 0, titleAt: 0, lastTxt: "" };
function priceStep() {
  PA.raf = 0;
  if (document.hidden) { PA.shown = PA.target; }
  else { const d = PA.target - PA.shown; PA.shown = Math.abs(d) < 0.05 ? PA.target : PA.shown + d * 0.35; if (PA.shown !== PA.target) PA.raf = requestAnimationFrame(priceStep); }
  const t = fmt(PA.shown, 1); if (t !== PA.lastTxt) { PA.lastTxt = t; priceTxt.nodeValue = t; }
}
function setPrice(p) {
  if (state.lastPrice != null && p !== state.lastPrice) { priceEl.classList.toggle("up", p > state.lastPrice); priceEl.classList.toggle("down", p < state.lastPrice); }
  PA.target = p; if (PA.shown == null) PA.shown = p;
  if (!PA.raf) PA.raf = requestAnimationFrame(priceStep);
  if (state.open24) { const c = (p / state.open24 - 1) * 100, t = `${c >= 0 ? "+" : ""}${c.toFixed(2)}% 24h`; if (t !== PA.chg) { PA.chg = t; $("chg").textContent = t; $("chg").style.color = c >= 0 ? C.up : C.down; } }
  const now = performance.now();
  if (now - PA.titleAt > 1000) { PA.titleAt = now; document.title = `${state.lastPrice != null && p < state.lastPrice ? "▼" : "▲"} ${fmt(p, 0)} · BTC Intelligence`; }
  state.lastPrice = p;
}

function onSnapshot(s) { state.snap = s; onSnapshotRender(s); if (s.heat) { state.heat.push({ ...s.heat, t: s.t, price: s.price }); if (state.heat.length > HEAT_COLS) state.heat.shift(); heatPush(); drawHeat(); } }
function onSnapshotRender(s) {
  renderHeader(s);
  if (s.price === s.price && s.price != null) setPrice(s.price);
  if (s.advice) renderAdvice(s.advice);
  if (s.direccion) renderDirection(s.direccion);
  renderAccount(s.account);
  syncPosLines((s.account && s.account.lines) || []);
  if (s.signals && Object.keys(s.signals).length) {
    renderSignals(s.signals);
    if (state.expert) setLevels(s.signals["15m"]);
  }
  renderContext(s.contexto);
  syncLevelLines();
  bus.emit("snap", s);
  renderPressure(s.pressure); renderVol(s.volatility || {}); renderExtras(s.extras); renderBook(s.book, s.walls || []); renderLists(s);
}

/* ---------------- contexto informativo (no cambia la recomendación) ---------------- */
const ARROW = { alcista: "↑", bajista: "↓", rango: "↔" };
function renderContext(c) {
  const el = $("ctxLine");
  if (!c) { el.hidden = true; return; }
  const parts = [];
  if (c.sesion) parts.push(`Sesión: ${esc(c.sesion)}` + (c.next_funding_min != null && c.next_funding_min <= 60 ? ` · funding en ${c.next_funding_min} min` : ""));
  const tf = c.estructura && c.estructura.por_tf;
  if (tf) parts.push("Estructura: " + ["15m", "1h", "4h"].filter((k) => tf[k]).map((k) => `${k} ${ARROW[tf[k].trend] || "↔"}`).join(" · "));
  el.hidden = !parts.length;
  el.innerHTML = parts.map((x) => `<div>${x}</div>`).join("");
  renderLiqMap(c);
}
function renderLiqMap(c) {
  const L = c.liquidaciones_estimadas, el = $("liqmap");
  if (!L || !L.mapa || !L.mapa.length) { el.innerHTML = `<div class="empty">Reuniendo datos (OI y operaciones)…</div>`; $("icebergs").innerHTML = ""; return; }
  const mx = Math.max(...L.mapa.map((b) => b.long_usd + b.short_usd), 1), px = state.snap?.price;
  const rows = L.mapa.slice().reverse().map((b) => `<div class="lr"><span>${fmt(b.price, 0)}</span><span class="bars"><i class="bl" style="width:${(b.long_usd / mx * 100).toFixed(1)}%"></i><i class="bs" style="width:${(b.short_usd / mx * 100).toFixed(1)}%"></i></span><span>${usd(b.long_usd + b.short_usd)}</span></div>`);
  el.innerHTML = rows.join("");
  const mg = (k, n) => (L[k] || []).slice(0, 1).map((x) => `${n} ${fmt(x.price, 0)} (${x.dist_pct >= 0 ? "+" : ""}${x.dist_pct.toFixed(2)}%, ~${usd(x.usd)})`).join("");
  $("liqNote").textContent = [mg("up", "imán ↑"), mg("down", "imán ↓")].filter(Boolean).join(" · ") + " · rojo = largos, verde = cortos";
  const ice = c.icebergs || [];
  $("icebergs").innerHTML = ice.length ? "Icebergs recientes: " + ice.map((e) => `<span class="tag ${e.side === "buy" ? "up" : "down"}">${e.side === "buy" ? "compra" : "venta"} oculta ${fmt(e.price, 1)} · ${usd(e.executed_usd)}</span>`).join(" ") : "Sin icebergs detectados.";
}

/* ---------------- asistente ---------------- */
const ACT = { LONG: ["long", "COMPRAR", "long · ganas si sube"], SHORT: ["short", "VENDER", "short · ganas si baja"],
  ESPERAR: ["wait", "ESPERAR", "no hagas nada por ahora"], VIGILAR: ["watch", "ATENTO", "aún no entres"], SALIR: ["exit", "CERRAR", "sal de la operación"] };
const pct = (a, b) => `${((a / b - 1) * 100).toFixed(2)}%`;

function renderDirection(d) {
  if (!d || !d.dir) return;
  const bar = $("dirBar"), up = d.dir_code > 0, dn = d.dir_code < 0;
  bar.className = `dirbar ${up ? "up" : dn ? "down" : "flat"}`;
  $("dirNow").textContent = up ? "Ahora: LONG ▲" : dn ? "Ahora: SHORT ▼" : "Sin ventaja clara";
  if (d.since_ms && d.dir_code) {
    const t = new Date(d.since_ms), hh = `${p2(t.getHours())}:${p2(t.getMinutes())}`;
    $("dirSince").textContent = `desde ${hh} a ${fmt(d.start_price, 0)}` + (d.invalidation ? ` · inválido si ${up ? "baja" : "sube"} de ${fmt(d.invalidation, 0)}` : "");
  } else $("dirSince").textContent = (d.reasons && d.reasons[0]) || "";
  const r = d.estadisticas && d.estadisticas.resumen;
  $("dirStats").textContent = r && r.n > 0 ? `Cambios pasados: ${r.aciertos} de ${r.n} llegaron a ±1 % a favor en 24 h (no es una probabilidad)`
    : "Aún sin historial de aciertos";
  $("dirBar").title = (d.reasons || []).concat(d.avisos || []).join("\n");
}

/* ---------------- predicción dibujada en la gráfica ---------------- */
const pred = { series: [], lines: [], data: null };
function predClear() {
  pred.series.forEach((s) => { try { chart.removeSeries(s); } catch (e) { /* */ } }); pred.series = [];
  pred.lines.forEach((l) => { try { candles.removePriceLine(l); } catch (e) { /* */ } }); pred.lines = [];
  $("predClear").hidden = true;
}
function interp(pts, t) {   // pts: [[t_ms, precio]] ordenados
  if (t <= pts[0][0]) return pts[0][1];
  for (let i = 1; i < pts.length; i++) if (t <= pts[i][0]) { const [t0, v0] = pts[i - 1], [t1, v1] = pts[i]; return v0 + (v1 - v0) * (t - t0) / (t1 - t0); }
  return pts[pts.length - 1][1];
}
function drawPred() {
  predClear();
  const p = pred.data, tf = TF_MS[state.tf], lb = state.lastBar;
  if (!p || !p.disponible || !lb) return;
  if (tf < 3e5) { toast({ title: "Predicción", text: "Cambia la gráfica a 5m o más para ver el dibujo." }); return; }
  const H = 24 * 36e5, n = Math.min(Math.ceil(H / tf), 600), step = H / n, t0 = lb.t;
  const T = (j) => t0 + j * step;
  const mk = (pts, opt, j0 = 0) => {
    const s = chart.addSeries(LC.LineSeries, { lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false, ...opt });
    const px0 = p.price, d = [{ time: ct(t0), value: px0 }];
    for (let j = 1; j <= n; j++) d.push({ time: ct(T(j)), value: interp(pts, p.t0 + j * step) });
    s.setData(d); pred.series.push(s); return s;
  };
  const col = p.dir_code > 0 ? C.up : p.dir_code < 0 ? C.down : "#9aa4b2";
  const label = `Predicción ${hhmmss(p.t).slice(0, 5)} · ${p.validado_real ? "comprobada" : "no validada"}`;
  const c = mk(p.linea_central, { color: col, lineWidth: 2, lineStyle: 1, lastValueVisible: true, title: label });
  mk(p.bandas["80"].hi, { color: "rgba(154,164,178,.7)", lineWidth: 1, lineStyle: 2 });
  mk(p.bandas["80"].lo, { color: "rgba(154,164,178,.7)", lineWidth: 1, lineStyle: 2 });
  const pl = (price, color, title, style, w = 1, ax = true) => price && pred.lines.push(candles.createPriceLine({ price, color, lineWidth: w, lineStyle: style, axisLabelVisible: ax, title }));
  if (p.target) {
    pl(p.target.price, C.up, `objetivo ${p.target.dist_pct}%`, 0, 2);
    pl(p.target.lo, "rgba(22,199,132,.45)", "", 3, 1, false); pl(p.target.hi, "rgba(22,199,132,.45)", "", 3, 1, false);
  }
  pl(p.invalidation, C.down, "invalidación", 0, 2);
  $("predClear").hidden = false;
  try { chart.timeScale().setVisibleRange({ from: ct(t0 - 70 * tf), to: ct(T(n) + 2 * step) }); } catch (e) { /* */ }
}
async function predict() {
  if (document.body.classList.contains("expert") && !document.querySelector('.grid > .card[data-pane="chart"].show') && matchMedia("(max-width:720px)").matches) showTab("chart");
  if (TF_MS[state.tf] < 36e5) await loadChart("1h");   // el dibujo es de 24 h: se ve proporcionado en 1h
  document.querySelectorAll("#tfs button").forEach((b) => b.classList.toggle("on", b.dataset.tf === state.tf));
  try { pred.data = await (await fetch("/api/prediction")).json(); } catch (e) { return; }
  if (!pred.data.disponible) { toast({ title: "Predicción", text: pred.data.motivo || "Sin datos suficientes." }); return; }
  drawPred();
}
$("predBtn").onclick = predict; $("dirPredict").onclick = predict;
$("predClear").onclick = () => { pred.data = null; predClear(); try { chart.timeScale().scrollToRealTime(); } catch (e) { /* */ } };

function renderAdvice(a) {
  if (!a || !a.action) return;
  const prev = state.advice; state.advice = a;
  const [cls, word, sub] = ACT[a.action] || ACT.ESPERAR;
  const el = $("heroAction");
  el.className = `action ${cls}`;
  el.innerHTML = `${word}<small>${sub}</small>`;
  $("heroHead").textContent = a.headline || "";
  $("heroReason").textContent = a.reason || "";
  const v = a.validated || {};
  $("valBadge").className = `vbadge ${v.ok ? "ok" : ""}`;
  $("valBadge").textContent = v.ok ? "✓ Comprobado en histórico" : "En prueba · practica sin dinero";
  $("valBadge").title = v.note || "";
  // P/L en vivo
  const pn = $("heroPnl");
  if (a.state === "activa" && a.pnl_pct != null) { pn.hidden = false; pn.textContent = `${a.pnl_pct >= 0 ? "+" : ""}${a.pnl_pct.toFixed(2)}%`; pn.style.color = a.pnl_pct >= 0 ? C.up : C.down; }
  else pn.hidden = true;
  // plan
  const p = a.plan, show = p && ["LONG", "SHORT", "VIGILAR"].includes(a.action);
  const tent = a.action === "VIGILAR";   // en VIGILAR el plan NO es una orden: se atenúa y no dice "Entrar"
  $("heroPlan").hidden = !show; $("heroPlan").classList.toggle("dim", tent);
  if (show) {
    const sideTxt = p.side > 0 ? "baja" : "sube";
    $("heroPlan").innerHTML = (tent ? `<div class="plan-title">Plan si se confirma (todavía NO entres)</div>` : "") +
      `<div class="tile"><label>${a.state === "activa" ? "Entraste en" : tent ? "Precio ahora" : "Entrar en"}</label><b>${fmt(p.entry, 0)}</b></div>
      <div class="tile stop"><label>Salir si ${sideTxt} a (stop)</label><b>${fmt(p.stop, 0)}</b><small>${pct(p.stop, p.entry)}</small></div>
      <div class="tile tp"><label>Objetivo 1 (asegura)</label><b>${fmt(p.tp1, 0)}</b><small>${pct(p.tp1, p.entry)}</small></div>
      <div class="tile tp"><label>Objetivo 2 (final)</label><b>${fmt(p.tp2, 0)}</b><small>${pct(p.tp2, p.entry)}</small></div>`
      + (p.tp2_nota ? `<div class="plan-title">Objetivo final en ${esc(p.tp2_nota)}</div>` : "");
  }
  // confianza
  const cf = a.confidence;
  $("heroConf").hidden = !cf || a.action === "ESPERAR";
  if (cf) $("heroConf").innerHTML = `<div class="lab"><span>Fuerza de la señal: <b>${cf.label}</b></span><span>${cf.score}/100</span></div>
    <div class="bar"><i style="width:${cf.score}%"></i></div><div class="lab" style="margin-top:4px"><span>${esc(cf.note)}</span></div>`;
  // por qué
  const items = (a.why || []).map((w) => `<li>${esc(w)}</li>`).concat((a.blocks || []).map((b) => `<li class="block">⏸ ${esc(b)}</li>`));
  $("heroWhy").hidden = !items.length; $("whyList").innerHTML = items.join("");
  // temporalidades
  const NAME = { "1m": "1 min", "5m": "5 min", "15m": "15 min", "1h": "1 hora", "4h": "4 horas", "1d": "1 día" };
  $("hzChips").innerHTML = Object.entries(a.horizons || {}).map(([h, x]) => {
    const c = x.bias === "alcista" ? "up" : x.bias === "bajista" ? "down" : "flat", ar = c === "up" ? "▲" : c === "down" ? "▼" : "■";
    return `<div class="hzc ${c}" title="${x.bias} ${x.intensity}/100"><b>${ar}</b>${NAME[h] || h}</div>`;
  }).join("");
  if (!prev || prev.action !== a.action || JSON.stringify(prev.plan) !== JSON.stringify(a.plan)) setLevels(state.snap?.signals?.["15m"]);
}

/* ---------------- calculadora: monto + apalancamiento ---------------- */
const calc = { manual: localStorage.getItem("cManual"), margin: +(localStorage.getItem("cMargin") || 100), lev: +(localStorage.getItem("cLev") || 5), side: localStorage.getItem("cSide") || "auto", t: null };
$("cMargin").value = calc.margin; $("cLev").value = calc.lev; $("cLevTxt").textContent = `×${calc.lev}`;
document.querySelectorAll("#cSide button").forEach((b) => b.classList.toggle("on", b.dataset.side === calc.side));
function calcChanged() {
  calc.margin = Math.max(1, +$("cMargin").value || 0); calc.lev = +$("cLev").value;
  $("cLevTxt").textContent = `×${calc.lev}`;
  localStorage.setItem("cMargin", calc.margin); localStorage.setItem("cLev", calc.lev); localStorage.setItem("cSide", calc.side);
  clearTimeout(calc.t); calc.t = setTimeout(runCalc, 150);
}
$("cMargin").addEventListener("input", calcChanged); $("cLev").addEventListener("input", calcChanged);
$("cSide").addEventListener("click", (e) => {
  if (!e.target.dataset.side) return; calc.side = e.target.dataset.side;
  if (calc.side !== "auto") { calc.manual = calc.side; localStorage.setItem("cManual", calc.manual); }
  document.querySelectorAll("#cSide button").forEach((b) => b.classList.toggle("on", b === e.target)); calcChanged();
});
async function runCalc() {
  let r;
  // En "Lo que diga el asistente" solo se adopta LONG/SHORT con una entrada real (nueva/activa); en ATENTO/ESPERAR no cambia de lado.
  const st = state.advice && state.advice.state, entry = st === "nueva" || st === "activa";
  const side = calc.side === "auto" && !entry && calc.manual ? calc.manual : calc.side;
  try { r = await (await fetch(`/api/plan?margin=${calc.margin}&leverage=${calc.lev}&side=${side}`)).json(); } catch (e) { return; }
  const out = $("cOut");
  runRisk(r);
  if (!r.ok) { out.innerHTML = `<div class="empty">${esc(r.waiting ? "Esperando señal del asistente (aún no hay una entrada confirmada)." : r.msg || "Sin datos")}</div>`; return; }
  const dir = r.side > 0 ? "LONG" : "SHORT", col = r.side > 0 ? C.up : C.down;
  const verdict = { ok: "✓ Operación con riesgo controlado", riesgo: "⚠ Riesgosa: revisa los avisos", peligro: "⛔ Peligrosa: no la hagas así" }[r.level];
  out.innerHTML = `<div class="grid2">
      <div class="tile stop"><label>STOP LOSS (${dir})</label><b>${fmt(r.stop, 0)}</b><small>${r.side > 0 ? "−" : "+"}${r.stop_pct}%</small></div>
      <div class="tile liq"><label>Te liquidan en</label><b>${r.liq ? fmt(r.liq, 0) : "—"}</b><small>${r.liq_pct}%</small></div>
      <div class="tile"><label>Si toca el stop pierdes</label><b class="amt" style="color:${C.down}">−$${fmt(r.loss_usdt, 2)}</b><small>${r.loss_pct_margin}% del monto</small></div>
      <div class="tile tp"><label>Objetivo 1 ${fmt(r.tp1, 0)}</label><b class="amt" style="color:${C.up}">+$${fmt(r.gain1_usdt, 2)}</b></div>
      <div class="tile"><label>Tamaño de la posición</label><b class="amt">${r.qty_btc} BTC</b><small class="amt">$${fmt(r.notional, 0)}</small></div>
      <div class="tile tp"><label>Objetivo 2 ${fmt(r.tp2, 0)}</label><b class="amt" style="color:${C.up}">+$${fmt(r.gain2_usdt, 2)}</b></div>
    </div>
    <div class="muted small" style="margin-top:6px">Entrada ≈ ${fmt(r.entry, 0)} · stop ${esc(r.stop_reason)} · comisiones ≈ $${fmt(r.fees_usdt, 2)} · liquidación ${esc(r.liq_note)}.
      Apalancamiento recomendado: <b style="color:var(--text)">×${r.rec_leverage}</b> (si toca el stop pierdes ≤ 10% del monto; te liquidarían a partir de ×${r.max_safe_leverage})
      ${calc.lev !== r.rec_leverage ? `<button class="btn uselev" onclick="document.getElementById('cLev').value=${r.rec_leverage};document.getElementById('cLev').dispatchEvent(new Event('input'))">Usar ×${r.rec_leverage}</button>` : ""}</div>
    <div class="verdict ${r.level}"><b>${verdict}</b>${r.warnings.length ? `<ul>${r.warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>` : ""}</div>
    <div class="muted small" style="margin-top:6px">En Binance: coloca la orden <b style="color:${col}">${dir}</b> con ×${calc.lev} y añade un <b>Stop Market</b> en <b>${fmt(r.stop, 0)}</b> (marca "Reducir solo / Cerrar posición").</div>`;
}
state.risk1 = localStorage.getItem("cRisk") === "1"; $("cRisk").checked = state.risk1;
$("cRisk").addEventListener("change", (e) => { state.risk1 = e.target.checked; localStorage.setItem("cRisk", state.risk1 ? "1" : "0"); runCalc(); });
async function runRisk(r) {
  const box = $("cRiskOut");
  if (!state.risk1 || !r || !r.ok) { box.innerHTML = ""; $("cRiskNote").textContent = ""; return; }
  let q;
  try { q = await (await fetch(`/api/risk-size?risk_pct=1&entry=${r.entry}&stop=${r.stop}&balance=${calc.margin}`)).json(); } catch (e) { return; }
  $("cRiskNote").textContent = q.balance_real ? "(con tu saldo real)" : "(con el monto escrito: cuenta no conectada)";
  if (!q.ok) { box.innerHTML = `<div class="msg riesgo">${esc((q.warnings || ["No se pudo calcular."]).join(" "))}</div>`; return; }
  box.innerHTML = `<div class="muted small">Para perder como máximo 1 % ($${fmt(q.loss_usdt, 2)}) si salta el stop en ${fmt(r.stop, 0)}: <b style="color:var(--text)">${q.qty} BTC</b> (≈ $${fmt(q.notional, 0)}), apalancamiento ×${q.leverage}, margen $${fmt(q.margin, 2)}.</div>
    ${(q.warnings || []).map((w) => `<div class="msg riesgo">${esc(w)}</div>`).join("")}`;
}
setInterval(runCalc, 3000);

/* ---------------- tu cuenta de Binance ---------------- */
$("eyeBtn").onclick = () => { document.body.classList.toggle("hideamt"); localStorage.setItem("hideamt", document.body.classList.contains("hideamt") ? "1" : "0"); };
if (localStorage.getItem("hideamt") === "1") document.body.classList.add("hideamt");
const INCOME = { REALIZED_PNL: "Ganancia/pérdida realizada", FUNDING_FEE: "Funding", COMMISSION: "Comisión", TRANSFER: "Transferencia", INSURANCE_CLEAR: "Liquidación (seguro)" };
function renderAccount(a) {
  const body = $("acctBody");
  const pb = $("heroPos");
  if (!a || !a.configured) {
    body.innerHTML = `<div class="empty">No conectada. Conéctala para ver tu saldo, tus posiciones y tus movimientos en tiempo real, y para que el asistente vigile tu stop.</div>
      <button class="btn primary" onclick="document.getElementById('connect').hidden=false">Cómo conectar (solo lectura)</button>`;
    pb.hidden = true; return;
  }
  if (a.status !== "ok") {
    body.innerHTML = `<div class="msg ${a.status === "rechazada" ? "peligro" : "info"}">${a.status === "rechazada" ? "⛔ Clave rechazada: " : a.status === "error" ? "Error: " : "Verificando permisos de la clave…"}${esc(a.msg || "")}</div>`;
    pb.hidden = true; return;
  }
  const pos = (a.positions || []);
  const mv = [...(a.trades || []).map((t) => ({ t: t.t, txt: `${t.side === "BUY" ? "Compra" : "Venta"} ${t.qty} BTC a ${fmt(t.price, 1)}`, v: t.pnl - (t.fee_asset === "USDT" ? t.fee : 0) })),
    ...(a.income || []).filter((x) => x.type !== "COMMISSION" && x.type !== "REALIZED_PNL").map((x) => ({ t: x.t, txt: INCOME[x.type] || x.type, v: x.amount }))]
    .sort((x, y) => y.t - x.t).slice(0, 15);
  const ord = (a.open_orders || []).map((o) => `<div class="li"><span class="t">${esc(({STOP_MARKET: "Stop", STOP: "Stop", TRAILING_STOP_MARKET: "Stop móvil", TAKE_PROFIT_MARKET: "Objetivo", TAKE_PROFIT: "Objetivo", LIMIT: "Límite", MARKET: "Mercado"})[o.type] || o.type)}</span><span>${o.side === "BUY" ? "Compra" : "Venta"} ${o.qty || ""} ${o.stopPrice ? "· activa en " + fmt(o.stopPrice, 0) : o.price ? "· a " + fmt(o.price, 0) : ""}</span><span></span></div>`).join("");
  body.innerHTML = `${a.demo ? '<div class="msg riesgo">CUENTA DEMO sintética (modo simulador)</div>' : ""}
    ${a.ip_restricted === false ? '<div class="msg riesgo">Tu clave no está restringida a tu IP. Es recomendable restringirla en Binance.</div>' : ""}
    <div class="kp"><div class="vbox"><h4>Saldo futuros</h4><div class="v amt">$${fmt(a.wallet, 2)}</div></div>
      <div class="vbox"><h4>Disponible</h4><div class="v amt">$${fmt(a.available, 2)}</div></div>
      <div class="vbox"><h4>PnL abierto</h4><div class="v amt" style="color:${a.unrealized >= 0 ? C.up : C.down}">${a.unrealized >= 0 ? "+" : ""}$${fmt(a.unrealized, 2)}</div></div></div>
    ${pos.length ? pos.map((p) => `<div class="li"><span class="t">${esc(p.symbol)}</span><span><span class="tag ${p.amt > 0 ? "up" : "down"}">${p.amt > 0 ? "LONG" : "SHORT"}</span>
      <span class="amt">${Math.abs(p.amt)}</span> · ×${p.leverage || "?"} · entrada ${fmt(p.entry, 1)} · liq. ${p.liq ? fmt(p.liq, 0) : "—"}</span>
      <b class="amt" style="color:${p.pnl >= 0 ? C.up : C.down}">${p.pnl >= 0 ? "+" : ""}${fmt(p.pnl, 2)}</b></div>`).join("") : '<div class="empty">Sin posiciones abiertas.</div>'}
    <div class="card-h sub"><h3>Órdenes abiertas</h3></div>${ord || '<div class="empty">Ninguna.</div>'}
    <div class="card-h sub"><h3>Movimientos recientes</h3></div>
    <div class="list">${mv.map((m) => `<div class="li"><span class="t">${hhmmss(m.t)}</span><span>${esc(m.txt)}</span><b class="amt" style="color:${m.v >= 0 ? C.up : C.down}">${m.v >= 0 ? "+" : ""}${fmt(m.v, 2)}</b></div>`).join("") || '<div class="empty">Sin movimientos.</div>'}</div>
    <div class="muted small">Actualizado ${hhmmss(a.updated_ms)} · se actualiza cada 3 s</div>`;
  // bloque "Tu posición" en el asistente
  const me = pos.find((p) => p.symbol === (state.snap?.symbol || "BTCUSDT"));
  if (me && a.guidance) {
    const g = a.guidance;
    pb.hidden = false;
    pb.innerHTML = `<div class="ph"><span>TU POSICIÓN: <span style="color:${me.amt > 0 ? C.up : C.down}">${me.amt > 0 ? "LONG" : "SHORT"}</span> ×${me.leverage || "?"}</span>
      <span class="pnlv amt" style="color:${me.pnl >= 0 ? C.up : C.down}">${me.pnl >= 0 ? "+" : ""}$${fmt(me.pnl, 2)}</span></div>
      <div class="pg"><span>Entrada<b>${fmt(me.entry, 0)}</b></span><span>Stop sugerido<b style="color:${C.down}">${fmt(g.suggested_stop, 0)}</b></span><span>Liquidación<b style="color:${C.warn}">${me.liq ? fmt(me.liq, 0) : "—"}</b></span></div>
      ${g.messages.map(([k, m]) => `<div class="msg ${k}">${esc(m)}</div>`).join("")}`;
  } else pb.hidden = true;
}

/* ---------------- mi diario (solo lectura) ---------------- */
async function loadJournal() {
  const box = $("jBody");
  let j;
  try { j = await (await fetch("/api/journal")).json(); } catch (e) { box.textContent = "No se pudo cargar el diario."; return; }
  if (!j.ok) { box.innerHTML = esc(j.msg || "Cuenta no conectada."); return; }
  const st = j.stats || {};
  if (!st.n) { box.innerHTML = `${j.demo ? "<b>DEMO</b> · " : ""}${esc(st.nota || "Aún no hay operaciones cerradas.")}`; return; }
  const col = (v) => v == null ? "" : `style="color:${v >= 0 ? C.up : C.down}"`;
  const tile = (l, v, c = "") => `<div class="tile"><label>${l}</label><b ${c}>${v}</b></div>`;
  box.innerHTML = `${j.demo ? "<b>DEMO (sintética)</b>" : ""}${st.muestra_pequena ? `<div class="msg info">Muestra pequeña (${st.n} operaciones): tómalo como pista, no como veredicto.</div>` : ""}
    <div class="jgrid">${tile("Operaciones", st.n)}${tile("% ganadoras", st.pct_ganadoras + "%")}
      ${tile("Ganancia media", st.ganancia_media == null ? "—" : "+$" + fmt(st.ganancia_media, 2), col(1))}${tile("Pérdida media", st.perdida_media == null ? "—" : "−$" + fmt(Math.abs(st.perdida_media), 2), col(-1))}
      ${tile("Factor de beneficio", st.factor_beneficio == null ? "—" : fmt(st.factor_beneficio, 2))}${tile("Neto", (st.pnl_neto >= 0 ? "+" : "−") + "$" + fmt(Math.abs(st.pnl_neto), 2), col(st.pnl_neto))}</div>
    ${(j.mistakes || []).filter((m) => m.tipo !== "muestra").map((m) => `<div class="msg ${m.nivel === "info" ? "info" : m.nivel}">${esc(m.texto)}</div>`).join("") || '<div class="muted small">Sin errores típicos detectados.</div>'}`;
}
$("journal").addEventListener("toggle", () => { if ($("journal").open) loadJournal(); });
setInterval(() => { if ($("journal").open) loadJournal(); }, 30000);

/* ---------------- preferencias: tipo de operación y frecuencia ---------------- */
async function loadPrefs() {
  try { const p = await (await fetch("/api/prefs")).json(); $("pStyle").value = p.estilo; $("pFreq").value = p.frecuencia; } catch (e) { /* opcional */ }
}
async function savePrefs() {
  try {
    await fetch("/api/prefs", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ estilo: $("pStyle").value, frecuencia: $("pFreq").value }) });
  } catch (e) { return; }
  setTimeout(() => { loadAdvisor(); runCalc(); }, 1200);   // el motor recalcula cada 1 s
}
$("pStyle").addEventListener("change", savePrefs); $("pFreq").addEventListener("change", savePrefs);

async function loadAdvisor() {
  try {
    const r = await (await fetch("/api/advisor?limit=30")).json(), h = r.history;
    const wr = h.n ? Math.round(h.wins / h.n * 100) : 0;
    $("advStats").innerHTML = `<div class="vbox"><h4>Recomendaciones</h4><div class="v">${h.n}</div></div>
      <div class="vbox"><h4>Ganadoras</h4><div class="v">${h.n ? wr + "%" : "—"}</div></div>
      <div class="vbox"><h4>Resultado total</h4><div class="v" style="color:${h.net_pct >= 0 ? C.up : C.down}">${h.n ? (h.net_pct >= 0 ? "+" : "") + h.net_pct.toFixed(2) + "%" : "—"}</div></div>`;
    $("advList").innerHTML = h.items.map((x) => {
      const res = x.result_pct == null ? '<span class="muted">abierta</span>' : `<b style="color:${x.result_pct >= 0 ? C.up : C.down}">${x.result_pct >= 0 ? "+" : ""}${x.result_pct.toFixed(2)}%</b>`;
      return `<div class="li adv-li"><span class="t">${new Date(x.open_t).toLocaleDateString("es-MX", { day: "2-digit", month: "short" })}<br>${hhmmss(x.open_t)}</span>
        <span><span class="tag ${x.side > 0 ? "up" : "down"}">${x.side > 0 ? "LONG" : "SHORT"}</span> ${fmt(x.entry, 0)} → ${x.exit ? fmt(x.exit, 0) : "…"} <small class="muted">${esc(x.why || "")}</small></span>${res}</div>`;
    }).join("") || `<div class="empty">Aún no hay recomendaciones cerradas. Cada vez que el asistente diga COMPRAR o VENDER, aquí verás cómo le fue realmente.</div>`;
  } catch (e) { /* reintenta */ }
}

/* ---------------- alertas ---------------- */
function renderAlerts(list) {
  patchList($("alerts"), list.map((a) => {
    const tag = a.dir > 0 ? "up" : a.dir < 0 ? "down" : "neu";
    let out = "";
    if (a.outcome && a.outcome.ret_bps) {
      out = Object.entries(a.outcome.ret_bps).map(([h, v]) => `<span style="color:${v * (a.dir || 1) >= 0 ? C.up : C.down}">${h}: ${v > 0 ? "+" : ""}${v} bps</span>`).join(" · ");
    } else out = '<span class="muted">midiendo resultado posterior…</span>';
    return `<div class="li"><span class="t">${hhmmss(a.t)}<br>${fmt(a.price, 0)}</span><div><div class="al-title"><span class="tag ${tag}">${esc(a.type)}</span>${esc(a.title)}</div>
      <div class="al-text">${esc(a.text)}</div><div class="al-out">${out}</div></div></div>`;
  }), `<div class="empty">Sin alertas todavía.</div>`);
}
async function loadAlerts() {
  try { const l = await (await fetch("/api/alerts?limit=150")).json(); state.markers = l; renderAlerts(l); refreshMarkers(); } catch (e) { /* reintenta en el siguiente ciclo */ }
}
let audio;
function beep(dir) {
  try {
    audio = audio || new (window.AudioContext || window.webkitAudioContext)();
    const o = audio.createOscillator(), g = audio.createGain();
    o.frequency.value = dir > 0 ? 880 : dir < 0 ? 440 : 660; g.gain.value = 0.08;
    o.connect(g); g.connect(audio.destination); o.start(); o.stop(audio.currentTime + 0.25);
  } catch (e) { /* sin audio */ }
}
function toast(a) {
  if (!state.expert && !["asistente", "prueba"].includes(a.type)) return;   // modo sencillo: solo avisos del asistente
  const el = document.createElement("div");
  el.className = `toast ${a.dir > 0 ? "up" : a.dir < 0 ? "down" : ""}`;
  el.innerHTML = `<b>${esc(a.title)}</b><div class="al-text">${esc(a.text)}</div>`;
  $("toasts").appendChild(el); setTimeout(() => el.remove(), 12000);
  if ("Notification" in window && Notification.permission === "granted" && document.hidden) {
    const opts = { body: `${fmt(a.price, 1)} · ${a.text}`.slice(0, 220), tag: `${a.type}-${a.horizon}`, icon: "/static/icon.svg" };
    navigator.serviceWorker?.ready.then((r) => r.showNotification(a.title, opts)).catch(() => new Notification(a.title, opts));
  }
}
$("notifBtn").onclick = async () => {
  if (!("Notification" in window)) { alert("Este navegador no admite notificaciones web. En iPhone: agrega la app a la pantalla de inicio (iOS 16.4+)."); return; }
  const p = await Notification.requestPermission(); $("notifBtn").textContent = p === "granted" ? "🔔 Activadas" : "🔕 Bloqueadas";
};
$("testBtn").onclick = () => fetch("/api/test-alert", { method: "POST" });
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});

/* ---------------- conexión (a prueba de fallos) ---------------- */
let ws = null, backoff = 1000, retryT = null, lastMsgAt = Date.now(), connectedAt = 0, everOpen = false, lastSync = 0;
const WATCHDOG_MS = 5000;

// Un repintado por frame como máximo: se guarda solo el último mensaje de cada tipo y se aplica en requestAnimationFrame.
const pend = { live: null, book: null, snap: null };
let rafId = 0, lastBookDraw = 0;
function schedule() { if (!rafId) rafId = requestAnimationFrame(flush); }
function flush() {
  rafId = 0;
  if (document.hidden) { pend.live = pend.book = pend.snap = null; return; }
  const { live, book, snap } = pend; pend.live = pend.book = pend.snap = null;
  try {
    if (snap) onSnapshot(snap);
    if (live) { onLiveBar(live.bars && live.bars[state.tf]); if (live.price != null) setPrice(live.price); window.__lastLiveT = live.t; }
    if (book && !snap) {   // el libro (DOM grande) a ritmo menor: máx. ~5/s
      const now = performance.now();
      if (now - lastBookDraw >= 180) { lastBookDraw = now; renderBook({ ...book }, (state.snap && state.snap.walls) || []); }
      else { pend.book = book; setTimeout(schedule, 200); }
    }
  } catch (e) { console.error(e); }
}

function connect() {
  clearTimeout(retryT); retryT = null;
  if (ws) { const o = ws; ws = null; o.onopen = o.onmessage = o.onclose = o.onerror = null; try { o.close(); } catch (e) { /* */ } }
  const proto = location.protocol === "https:" ? "wss" : "ws";
  let w;
  try { w = new WebSocket(`${proto}://${location.host}/ws${location.search}`); } catch (e) { scheduleRetry(); return; }
  ws = w; connectedAt = Date.now();
  w.onopen = () => { backoff = 1000; lastMsgAt = Date.now(); if (everOpen) resync(); everOpen = true; };
  w.onmessage = (ev) => {
    lastMsgAt = Date.now();
    if (document.hidden && !ev.data.startsWith('{"type":"alert"')) return;   // pestaña oculta: ni parsear ni pintar; al volver se repinta todo
    let m; try { m = JSON.parse(ev.data); } catch (e) { return; }
    if (m.type === "live") { pend.live = m; schedule(); }
    else if (m.type === "book") { pend.book = m.book; schedule(); }
    else if (m.type === "snapshot") { pend.snap = m.data; schedule(); }
    else if (m.type === "fp" || m.type === "trade_big" || m.type === "liq" || m.type === "oi") bus.emit("ws", m);
    else if (m.type === "alert") { toast(m.alert); loadAlerts(); if (m.alert.type === "asistente") { beep(m.alert.dir); loadAdvisor(); } }
  };
  w.onclose = () => { if (ws === w) scheduleRetry(); };
  w.onerror = () => { try { w.close(); } catch (e) { /* */ } };
}
function scheduleRetry() {
  if (retryT) return;
  retryT = setTimeout(() => { retryT = null; connect(); }, backoff); backoff = Math.min(backoff * 2, 5000);
}
// Rellena huecos tras una reconexión o al volver a la app: velas, alertas, asistente y calculadora.
function resync(force) {
  const now = Date.now(); if (!force && now - lastSync < 1500) return; lastSync = now;
  loadChart(state.tf, { keep: true }); loadAlerts(); loadAdvisor(); loadPrefs(); load24h(); runCalc();
}
function wake() { backoff = 1000; connect(); resync(true); }   // Safari mata el WebSocket en segundo plano
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible") return;
  wake();
  if (state.snap) { try { H.ok = false; onSnapshotRender(state.snap); drawHeat(); } catch (e) { console.error(e); } }   // repintar todo al volver
});
window.addEventListener("pageshow", wake);
window.addEventListener("online", wake);
// Vigilante: sin mensajes en 5 s => cerrar y reconectar. Ping cada 15 s para mantener vivo el canal.
setInterval(() => {
  const now = Date.now();
  if (document.visibilityState === "hidden") return;
  if (!ws || ws.readyState > 1) { if (!retryT) scheduleRetry(); }
  else if (now - Math.max(lastMsgAt, connectedAt) > WATCHDOG_MS) { backoff = 1000; connect(); }
}, 1000);
setInterval(() => { try { if (ws && ws.readyState === 1) ws.send("ping"); } catch (e) { /* */ } }, 15000);
// Resincronización completa de la gráfica cada 5 min (sin mover la vista si el usuario se desplazó).
setInterval(() => loadChart(state.tf, { keep: true }), 300000);
// Indicador "Actualizado hace X s"
function updateAge() {
  const el = $("age"); if (!el) return;
  const s = (Date.now() - lastMsgAt) / 1000;
  if (s < 3) { el.className = "age ok"; el.textContent = `Actualizado hace ${Math.floor(s)} s`; }
  else if (s < 10) { el.className = "age slow"; el.textContent = `Actualizado hace ${Math.floor(s)} s`; }
  else { el.className = "age bad"; el.textContent = "Reconectando…"; }
}
setInterval(updateAge, 500); updateAge();

/* ---------------- pestañas (teléfono, modo experto) ---------------- */
function showTab(tab) {
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
  document.querySelectorAll(".grid > .card").forEach((c) => c.classList.toggle("show", c.dataset.pane === tab));
  if (tab === "chart") setTimeout(drawHeat, 50);
}
$("tabs").addEventListener("click", (e) => e.target.dataset.tab && showTab(e.target.dataset.tab));
window.addEventListener("resize", () => drawHeat());
window.addEventListener("orientationchange", () => { drawHeat(); setTimeout(drawHeat, 300); setTimeout(drawHeat, 900); });
if (window.matchMedia) { const mq = matchMedia("(orientation: portrait)"); (mq.addEventListener ? mq.addEventListener("change", () => setTimeout(drawHeat, 300)) : null); }

/* ---------------- modo experto ---------------- */
function setExpert(on) {
  state.expert = on; localStorage.setItem("expert", on ? "1" : "0");
  document.body.classList.toggle("expert", on); $("expertToggle").checked = on;
  [ema9S, ema21S, vwapS].forEach((x) => x.applyOptions({ visible: on }));
  bus.emit("mode", on); refreshMarkers();
  showTab("assist");
  setLevels(state.snap?.signals?.["15m"]);
  syncLevelLines();
  if (on) setTimeout(drawHeat, 50);
}
$("expertToggle").addEventListener("change", (e) => setExpert(e.target.checked));

/* ---------------- ajustes y ayuda ---------------- */
$("settingsBtn").onclick = () => { $("settings").hidden = false; };
$("settings").addEventListener("click", (e) => { if (e.target.id === "settings") $("settings").hidden = true; });
$("lanBtn").onclick = async () => {
  const box = $("lanOut"); box.hidden = false; box.textContent = "Consultando…";
  const steps = `<ol class="steps"><li>Cierra el programa y vuelve a iniciarlo con <b>"Iniciar para iPhone-iPad.bat"</b> (en Linux/Mac: <code>BTCI_LAN=1 ./iniciar.sh</code>).</li>
    <li>El iPhone/iPad debe estar en la <b>misma red wifi</b> que la computadora.</li>
    <li>Si Windows pregunta por el firewall, pulsa <b>Permitir acceso</b>.</li>
    <li>Vuelve a abrir esta ventana y pulsa este botón para ver el código QR.</li>
    <li>En Safari: <b>Compartir → Agregar a inicio</b>.</li></ol>`;
  try {
    const r = await fetch("/api/lan-info");
    if (r.status === 403) { box.innerHTML = `<div class="msg riesgo">Este botón solo funciona abriendo la app en la propia computadora (http://127.0.0.1).</div>`; return; }
    const d = await r.json();
    if (d.enabled && d.url) {
      let svg = "";
      try { const q = window.qrcode(0, "M"); q.addData(d.url); q.make(); svg = q.createSvgTag({ cellSize: 6, margin: 3, scalable: true }); } catch (e) { svg = ""; }
      box.innerHTML = `<div class="qr">${svg}</div><p class="small">Apunta la cámara del iPhone/iPad al código, o escribe:<br><a href="${esc(d.url)}" target="_blank" rel="noopener"><b>${esc(d.url)}</b></a></p>
        <p class="muted small">Luego en Safari: <b>Compartir → Agregar a inicio</b>. Misma red wifi.</p>`;
    } else box.innerHTML = `<div class="msg info">${esc(d.help || "El acceso desde iPhone/iPad no está activado.")}</div>${steps}`;
  } catch (e) { box.innerHTML = `<div class="msg riesgo">No se pudo consultar la información de red.</div>${steps}`; }
};
$("settingsSave").onclick = () => { $("settings").hidden = true; };
$("connect").addEventListener("click", (e) => { if (e.target.id === "connect") $("connect").hidden = true; });
$("help").hidden = localStorage.getItem("helpOk") === "1";
$("helpOk").onclick = () => { localStorage.setItem("helpOk", "1"); $("help").hidden = true; };
$("helpShow").onclick = () => { localStorage.removeItem("helpOk"); $("help").hidden = false; $("settings").hidden = true; };

async function load24h() {
  try { const r = await (await fetch("/api/candles?tf=1h&limit=25")).json(); if (r.length > 24) state.open24 = r[r.length - 25].c; else if (r.length) state.open24 = r[0].o; } catch (e) { /* opcional */ }
}
(async function init() {
  connect();
  await loadChart("5m"); setExpert(state.expert); load24h(); loadAlerts(); loadAdvisor(); loadPrefs(); setTimeout(runCalc, 1500);
  setInterval(loadAlerts, 30000); setInterval(load24h, 300000); setInterval(loadAdvisor, 15000);
})();

// Versión instalada (para saber si tienes lo último)
fetch("/api/health").then((r) => r.json()).then((h) => { const el = document.getElementById("appVer"); if (el && h.version) el.textContent = "· versión " + h.version; }).catch(() => {});
