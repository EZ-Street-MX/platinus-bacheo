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
// Dinero y porcentajes con un solo formato: "−$1.75", "+$9.00", "+0.72 %" / "−0.72 %" (signo en el sentido de la operación: stop = pérdida, objetivo = ganancia, también en SHORT).
const $m = (x, d = 2, plus = false) => (x == null || isNaN(x)) ? "—" : `${x <= -(0.5 / 10 ** d) ? "−" : plus ? "+" : ""}$${fmt(Math.abs(x), d)}`;
const pctS = (x, d = 2) => `${x <= -(0.5 / 10 ** d) ? "−" : "+"}${Math.abs(x).toFixed(d)} %`;
const tradePct = (side, ref, v) => (v / ref - 1) * 100 * side;   // side: +1 largo, −1 corto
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

/* ---------------- capas de la gráfica: un interruptor por elemento dibujado (menú "Capas", estado en localStorage "layers4") ---------------- */
const LY = (() => {
  const G = [
    ["Esencial", [["vol", "Volumen"], ["hilo", "Máximo y mínimo visibles"], ["mypos", "Mi operación (entrada, stop, objetivo)"], ["key", "Piso o techo más importante"], ["micro", "Piso y techo cercanos"],
      ["analisis", "Plan de «Analizar ahora» (caja verde/roja)"], ["objLbl", "Etiquetas completas de los objetivos"], ["plan", "Plan del asistente (entrada, stop, objetivos)"], ["sig", "Flechas de señales pasadas"], ["mark", "Marcadores de alertas"], ["pos", "Mi operación (herramienta para dibujar)"], ["cambio", "Posible cambio (▼ techo / ▲ piso amarillas; sin ventaja comprobada)"]]],
    ["Niveles", [["trend", "Línea de tendencia y canal (guía visual)"], ["sr", "Pisos y techos finos"], ["microAll", "Todos los pisos y techos cercanos"], ["lvl", "Zona de más volumen (POC), precio medio y extremos"], ["r1h", "Rango probable próximo (2 líneas punteadas, según la temporalidad)"], ["range", "Rango probable (abanico de precio)"],
      ["sar", "Parabolic SAR (bolitas de tendencia)"], ["st", "Supertrend (10, 3)"], ["pred", "Plan en la gráfica"], ["vp", "Volumen por precio"]]],
    ["Flujo", [["abs", "Absorción"], ["bub", "Operaciones grandes (burbujas)"], ["fp", "Footprint (compras y ventas por precio)"], ["liqE", "Zonas donde podrían cerrar posiciones (estimado)"], ["liqR", "Cierres forzados reales"]], 1],
    ["Indicadores", [["ema", "Promedios móviles (EMA 9 / 21)"], ["vwap", "Precio medio del día (VWAP)"], ["cvd", "Compras menos ventas (CVD)"], ["oi", "Contratos abiertos (OI)"], ["macd", "MACD"]], 1],
  ];
  const KEYS = G.flatMap((g) => g[1].map((x) => x[0])), MIN = { mypos: 1, key: 1, hilo: 1 }, subs = [];
  const ls = (k) => localStorage.getItem(k), DEF = { analisis: true, hilo: true, r1h: true, sar: true, cambio: true, micro: true };       // capas encendidas por defecto aunque no estén guardadas
  let st = null;
  const cur = (k) => (k in st ? !!st[k] : !!DEF[k]); try { st = JSON.parse(ls("layers4") || "null"); } catch (e) { st = null; }
  if (!st) {   // migra preferencias anteriores (solo lo que el usuario fijó explícitamente)
    st = Object.assign({}, MIN);
    for (const [old, k] of [["showNk", "key"], ["showMicro", "micro"], ["showPos", "mypos"], ["showLvl", "lvl"]]) if (ls(old) != null) st[k] = ls(old) === "1" ? 1 : 0;
    try { const t = JSON.parse(ls("tools2") || "{}") || {}, m = t[ls("expert") === "1" ? "expert" : "simple"] || {}; for (const k in m) if (KEYS.includes(k)) st[k] = m[k] ? 1 : 0; } catch (e) { /* */ }
    if (ls("predOn") === "1") { st.pred = 1; }
    try { localStorage.setItem("layers4", JSON.stringify(st)); } catch (e) { /* */ }
  }
  if (!ls("lyfix2")) { st.mypos = 1; st.range = 0; try { localStorage.setItem("lyfix2", "1"); localStorage.setItem("layers4", JSON.stringify(st)); } catch (e) { /* */ } }   // migra: mi operación visible, abanico azul apagado
  if (!ls("lyfix3")) {   // migra: gráfica limpia para scalping (solo velas, SAR, piso/techo principal, mi operación y el plan); lo demás en Capas
    for (const k of ["micro", "microAll", "trend", "sr", "lvl", "range", "vp", "abs", "bub", "fp", "liqE", "liqR", "ema", "vwap", "cvd", "oi", "macd", "st", "sig", "mark", "plan", "objLbl"]) st[k] = 0;
    Object.assign(st, { key: 1, mypos: 1, hilo: 1, sar: 1, r1h: 1, analisis: 1 });
    try { localStorage.setItem("lyfix3", "1"); localStorage.setItem("layers4", JSON.stringify(st)); } catch (e) { /* */ }
  }
  if (!ls("lyfix4")) { st.micro = 1; try { localStorage.setItem("lyfix4", "1"); localStorage.setItem("layers4", JSON.stringify(st)); } catch (e) { /* */ } }   // migra: vuelven las zonas de piso (verde) y techo (rojo) cercanas, a petición del usuario
  const save = () => { try { localStorage.setItem("layers4", JSON.stringify(st)); } catch (e) { /* */ } };
  const emit = (k) => subs.forEach((f) => { try { f(k); } catch (e) { console.error(e); } });
  return {
    G, KEYS, get: (k) => cur(k),
    set(k, on) { if (cur(k) === !!on) return; st[k] = on ? 1 : 0; save(); emit(k); },
    preset(n) { st = n === "full" ? Object.fromEntries(KEYS.map((k) => [k, 1])) : Object.assign({}, MIN); save(); emit(null); },
    on: (f) => subs.push(f),
  };
})();

/* ---------------- gráfica de velas + CVD ---------------- */
const chart = LC.createChart($("chart"), {
  autoSize: true,
  layout: { background: { color: "#141820" }, textColor: C.muted, fontSize: 12, panes: { separatorColor: C.line } },
  grid: { vertLines: { color: "#1b2029" }, horzLines: { color: "#1b2029" } },
  rightPriceScale: { borderColor: C.line }, timeScale: { borderColor: C.line, timeVisible: true, secondsVisible: true, rightOffset: 6 },
  crosshair: { mode: 0 },
  // Mover la gráfica arriba/abajo: con ratón arrastrando; con dedo solo si "Mover" está activo (si no, el dedo hace scroll de la página); el eje de precios siempre escala/mueve
  handleScroll: { mouseWheel: true, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
  handleScale: { mouseWheel: true, pinch: true, axisPressedMouseMove: { time: true, price: true }, axisDoubleClickReset: { time: true, price: true } },
});
const candles = chart.addSeries(LC.CandlestickSeries, { autoscaleInfoProvider: (orig) => { const r = orig(), pr = typeof PosTool !== "undefined" && PosTool.planRange && PosTool.planRange();
    if (r && pr) { const pad = (pr.hi - pr.lo) * 0.08; r.priceRange = { minValue: Math.min(r.priceRange.minValue, pr.lo - pad), maxValue: Math.max(r.priceRange.maxValue, pr.hi + pad) }; } return r; }, upColor: C.up, downColor: C.down, borderVisible: false, wickUpColor: C.up, wickDownColor: C.down });
candles.priceScale().applyOptions({ scaleMargins: { top: 0.1, bottom: 0.2 } });   // aire arriba y abajo: las velas no tocan los bordes ni el volumen
const VISTA_VELAS = 90;   // vista por defecto: ~90 velas (en 1m = hora y media), como Binance en el celular
function vistaNormal() {   // zoom estándar: últimas VISTA_VELAS velas, la última con espacio a la derecha, escala de precio automática
  try {
    const n = state.times.length; if (!n) return;
    chart.priceScale("right").applyOptions({ autoScale: true });
    chart.timeScale().setVisibleLogicalRange({ from: n - 1 - VISTA_VELAS, to: n - 1 + 8 });
  } catch (e) { /* */ }
}
const volume = chart.addSeries(LC.HistogramSeries, { priceFormat: { type: "volume" }, priceScaleId: "vol", lastValueVisible: false, priceLineVisible: false });
chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } });
const lineOpts = (color) => ({ color, lineWidth: 1, lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false });
const vwapS = chart.addSeries(LC.LineSeries, lineOpts("#c792ea"));
const ema9S = chart.addSeries(LC.LineSeries, lineOpts("#4c8dff"));
const ema21S = chart.addSeries(LC.LineSeries, lineOpts("#f5b80b"));
const sarS = chart.addSeries(LC.LineSeries, { color: "#f5c518", lineWidth: 1, lineVisible: false, pointMarkersVisible: true, pointMarkersRadius: 2, lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false });
const stS = chart.addSeries(LC.LineSeries, { lineWidth: 2, lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false });
/* Parabolic SAR (0.02, 0.2) y Supertrend (10, 3) con velas CERRADAS; el punto de la vela abierta es el ya fijado al abrirla.
   Indicadores clásicos de seguimiento de tendencia: guía visual, sin ventaja direccional comprobada (docs/research/tendencia.md). */
function calcSar(b, step = 0.02, max = 0.2) {
  const out = []; if (b.length < 3) return out;
  let up = b[1].c >= b[0].c, sar = up ? b[0].l : b[0].h, ep = up ? b[1].h : b[1].l, af = step;
  for (let i = 1; i < b.length; i++) {
    out.push({ t: b[i].t, v: sar });   // SAR válido para la vela i (calculado con velas < i)
    const x = b[i];
    if (up) {
      if (x.l < sar) { up = false; sar = ep; ep = x.l; af = step; }
      else { if (x.h > ep) { ep = x.h; af = Math.min(max, af + step); } sar = Math.min(sar + af * (ep - sar), b[i - 1].l, x.l); }
    } else {
      if (x.h > sar) { up = true; sar = ep; ep = x.h; af = step; }
      else { if (x.l < ep) { ep = x.l; af = Math.min(max, af + step); } sar = Math.max(sar + af * (ep - sar), b[i - 1].h, x.h); }
    }
  }
  out.next = sar; return out;
}
function calcSt(b, n = 10, m = 3) {
  const out = []; let atr = null, fu = null, fl = null, up = true;
  for (let i = 1; i < b.length; i++) {
    const x = b[i], pc = b[i - 1].c, tr = Math.max(x.h - x.l, Math.abs(x.h - pc), Math.abs(x.l - pc));
    atr = atr == null ? tr : (atr * (n - 1) + tr) / n; if (i < n) continue;
    const mid = (x.h + x.l) / 2, bu = mid + m * atr, bl = mid - m * atr;
    fu = fu == null || bu < fu || pc > fu ? bu : fu; fl = fl == null || bl > fl || pc < fl ? bl : fl;
    if (up && x.c < fl) up = false; else if (!up && x.c > fu) up = true;
    out.push({ t: x.t, v: up ? fl : fu, up });
  }
  return out;
}
function drawTrendInd() {
  const b = state.closed || [], ob = state.lastBar;
  if (LY.get("sar")) {
    const s = calcSar(b), d = s.map((o) => ({ time: ct(o.t), value: o.v }));
    if (ob && s.next != null && (!b.length || ob.t > b[b.length - 1].t)) d.push({ time: ct(ob.t), value: s.next });
    sarS.setData(d);
  } else sarS.setData([]);
  if (LY.get("st")) stS.setData(calcSt(b).map((o) => ({ time: ct(o.t), value: o.v, color: o.up ? "#16c784" : "#f0465a" })));
  else stS.setData([]);
}
let cvdS = null;   // panel CVD: solo en modo experto (se crea/elimina para no dejar un panel vacío)
function ensureCvd(on) {
  if (on && !cvdS) {
    cvdS = chart.addSeries(LC.LineSeries, { color: "#5ad8e6", lineWidth: 2, priceLineVisible: false, title: "CVD" }, chart.panes().length);
    cvdS.setData(state.cvdData || []);
  } else if (!on && cvdS) { chart.removeSeries(cvdS); cvdS = null; }
  bus.emit("panes");
}
/* botones "Mover" (el dedo arrastra la gráfica arriba/abajo) y "Auto" (reajusta el rango de precios solo) */
const mv = { on: localStorage.getItem("mvon") != null ? localStorage.getItem("mvon") === "1" : matchMedia("(pointer: coarse)").matches };   // táctil: la gráfica sigue al dedo de inicio
function chartVertPaint() {
  const manual = !chart.priceScale("right").options().autoScale;
  $("mvBtn").classList.toggle("on", mv.on); $("mvBtn").setAttribute("aria-pressed", mv.on ? "true" : "false");
  $("mvBtn").textContent = mv.on ? "↕ Gráfica: se mueve" : "↕ Gráfica: fija"; $("autoBtn").classList.toggle("on", !manual);
  $("chart").classList.toggle("mv", mv.on);
}
const mvApply = () => chart.applyOptions({ handleScroll: { vertTouchDrag: mv.on } });
$("mvBtn").onclick = () => { mv.on = !mv.on; try { localStorage.setItem("mvon", mv.on ? "1" : "0"); } catch (e) { /* */ } mvApply(); chartVertPaint(); };
mvApply();
$("autoBtn").onclick = () => { vistaNormal(); chartVertPaint(); };   // "Ajustar escala" = vuelve al zoom normal (tiempo y precio)
{ // al empezar un arrastre vertical (ratón; dedo solo con "Mover") se apaga el autoajuste para que la gráfica siga al dedo
  let d0 = null;
  $("chart").addEventListener("pointerdown", (e) => { d0 = { x: e.clientX, y: e.clientY, touch: e.pointerType === "touch" }; }, { passive: true });
  $("chart").addEventListener("pointermove", (e) => {
    if (!d0 || (d0.touch && !mv.on) || Math.abs(e.clientY - d0.y) < 5 || Math.abs(e.clientY - d0.y) < Math.abs(e.clientX - d0.x)) return;
    if (chart.priceScale("right").options().autoScale) { chart.priceScale("right").applyOptions({ autoScale: false }); chartVertPaint(); }
  }, { passive: true });
  addEventListener("pointerup", () => { d0 = null; }); addEventListener("pointercancel", () => { d0 = null; });
}
for (const ev of ["pointerup", "wheel", "touchend", "dblclick"]) $("chart").addEventListener(ev, () => setTimeout(chartVertPaint, 60), { passive: true });
chartVertPaint();
const markersApi = LC.createSeriesMarkers ? LC.createSeriesMarkers(candles, []) : null;

function volBar(b) { return { time: ct(b.t), value: b.v, color: (2 * b.bv - b.v) >= 0 ? "rgba(22,199,132,.45)" : "rgba(240,70,90,.45)" }; }
function candle(b) { return { time: ct(b.t), open: b.o, high: b.h, low: b.l, close: b.c }; }

function emaStep(prev, x, n) { const a = 2 / (n + 1); return prev == null ? x : a * x + (1 - a) * prev; }

let loadSeq = 0;
// opts.keep: resincroniza sin mover la vista si el usuario se desplazó hacia atrás (si está en tiempo real, sigue el auto-scroll).
async function loadChart(tf, opts = {}) {
  const seq = ++loadSeq, tfChanged = tf !== state.tf;
  state.tf = tf; if (typeof renderMicro === "function") renderMicro(); try { renderPronos(state.snap); } catch (e) { /* */ }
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
  state.lastBar = rows[rows.length - 1]; state.closed = rows.slice(0, -1).slice(-1500);
  state.cvdData = cvd; state.times = cd.map((x) => x.time);
  candles.setData(cd); volume.setData(vd); if (cvdS) cvdS.setData(cvd); ema9S.setData(e9); ema21S.setData(e21); vwapS.setData(vw);
  try { drawTrendInd(); } catch (e) { console.error(e); }
  updateLiveIndicators(state.lastBar);
  refreshMarkers();
  if (pred.data) drawPred();
  if (opts.keep && !atRT && vis) { try { ts.setVisibleRange(vis); } catch (e) { /* */ } }
  else if (tfChanged || !vis) vistaNormal();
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
    if (state.closed) { state.closed.push(lb); if (state.closed.length > 1600) state.closed.splice(0, 100); }
    state.lastBar = b; try { drawTrendInd(); } catch (e) { console.error(e); }
  }
  state.lastBar = b;
  try {
    candles.update(candle(b)); volume.update(volBar(b)); updateLiveIndicators(b);
    const tt = ct(b.t), T = state.times; if (!T.length || T[T.length - 1] < tt) { T.push(tt); bus.emit("newbar"); }
  } catch (e) { loadChart(state.tf, { keep: true }); }
}

/* ---- líneas horizontales (nivel clave, S/R finos, plan, mi operación, más niveles): una sola primitiva (prims.js LevelLines) con etiquetas cortas,
   prioridad y anti-solape; las razones salen al tocar/pasar el cursor y en la tarjeta ---- */
const POS_STYLE = { entrada: ["#6ea8ff", 1], stop: [C.down, 0], objetivo: [C.up, 0], liquidacion: ["#ff8c1a", 1] };   // color, 1 = punteada
const LVL_COL = { poc: "rgba(245,184,11,.4)", vah: "rgba(110,168,255,.35)", val: "rgba(110,168,255,.35)", vwap: "rgba(180,120,255,.4)", high: "rgba(138,147,163,.35)", low: "rgba(138,147,163,.35)" };
const NK_COL = { soporte: "22,199,132", resistencia: "240,70,90" };
const f0 = (v) => Math.round(v).toLocaleString("en-US");
function microShown() {   // zonas 1-5m a dibujar: las más cercanas arriba y abajo (capa "micro") o todas ("microAll")
  const z = state.snap?.micro?.[state.tf], px = state.snap?.price;
  if (!z || !z.length || !["1m", "5m"].includes(state.tf)) return [];
  if (LY.get("microAll")) return z;
  if (!LY.get("micro") || !px) return [];
  // rol del servidor (MicroTracker, cambia solo al cierre 5m): piso = soporte más alto, techo = resistencia más baja (no parpadea con cada tick)
  const below = z.filter((x) => x.tipo === "soporte").sort((a, b) => b.hasta - a.hasta)[0], above = z.filter((x) => x.tipo === "resistencia").sort((a, b) => a.desde - b.desde)[0];
  return [below, above].filter(Boolean);
}
/* rol y "roto" vienen del servidor (NivelClaveTracker): solo cambian al cierre de vela 5m, no con cada tick (antes parpadeaba) */
function nkInfo(k, px) { return { tipo: k.tipo, cruzado: !!k.roto }; }   // eslint-disable-line no-unused-vars
/* nombre del nivel: si se rompió con cierre 5m conserva su rol original: "Piso roto" / "Techo roto" */
const nkName = (k, nk) => (nk.cruzado ? ((k.tipo_orig || (k.tipo === "soporte" ? "resistencia" : "soporte")) === "soporte" ? "Piso roto" : "Techo roto") : nk.tipo === "soporte" ? "Piso" : "Techo");
const nkStat = (k) => (k.estadistica && k.estadistica.texto ? ` · ${k.estadistica.texto} (n=${k.estadistica.n})` : "");   // solo si está validado (niveles_v2)
function rebuildLines() {
  const lp = window.levelPrim; if (!lp) return;
  const it = [], snap = state.snap, c = snap?.contexto, px = snap?.price, zs = microShown(), tol = px ? px * 0.0004 : 0;
  const near = (a, b) => Math.abs(a - b) <= tol, inZone = (v) => zs.some((z) => v >= z.desde - tol && v <= z.hasta + tol);
  if (LY.get("mypos")) for (const l of state.posData || []) { const st = POS_STYLE[l.kind]; if (st && l.price > 0) it.push({ price: l.price, color: st[0], w: 1.5, dash: st[1] ? [5, 4] : [], label: ({ entrada: "Entr", stop: "Stop", objetivo: "Obj", liquidacion: "Liq" })[l.kind] || "", pr: 100, tip: String(l.label || l.kind) }); }
  const k = c && c.nivel_clave;
  const nk = k && nkInfo(k, px);
  if (LY.get("key") && k && !inZone(k.precio) && !zs.some((z) => ((z.desde + z.hasta) / 2 <= px) === (nk.tipo === "soporte"))) {   // si ya hay zona dibujada de ese lado (o la clave está dentro de una), no se repite: 1 piso + 1 techo
    const rz = (k.razones || []).join(" + ");
    it.push({ price: k.precio, color: `rgba(${NK_COL[nk.tipo]},.8)`, w: 3, dash: nk.cruzado ? [5, 4] : [], label: nkName(k, nk), pr: 80, tip: `${nkName(k, nk)} importante${nk.cruzado ? " (el precio ya lo cruzó)" : ""} ${f0(k.precio)}${rz ? " · " + rz : ""}${nkStat(k)}` });
  }
  const p = state.advice && state.advice.plan;
  if (LY.get("plan") && p && ["LONG", "SHORT", "VIGILAR"].includes(state.advice.action)) {
    const t = state.advice.action === "VIGILAR" ? " ?" : "";
    for (const [v, col, lb, d] of [[p.entry, "rgba(232,235,240,.7)", "Entrar", 0], [p.stop, "rgba(240,70,90,.75)", "Salir si pierde", 0], [p.tp1, "rgba(22,199,132,.45)", LY.get("objLbl") ? "Ganancia 1" : "G1", 1], [p.tp2, "rgba(22,199,132,.45)", LY.get("objLbl") ? "Ganancia 2" : "G2", 0]])
      if (v) it.push({ price: v, color: col, w: 1, dash: d ? [4, 4] : [], label: "", pr: 60, tip: `Plan del asistente: ${lb.toLowerCase()} ${f0(v)}` });
  }
  if (LY.get("sr")) {
    const sg = snap?.signals?.["15m"]?.levels, cand = [];
    if (c) for (const x of [c.soporte, c.resistencia]) if (x) cand.push([x.precio, px ? x.precio <= px : x.tipo === "soporte", 2, x.tipo === "soporte"]);
    if (sg) { (sg.supports || []).slice(0, 2).forEach((v) => cand.push([v, px ? v <= px : true, 3, true])); (sg.resistances || []).slice(0, 2).forEach((v) => cand.push([v, px ? v <= px : false, 3, false])); }
    for (const [v, sup, n, sup0] of cand) {
      const rt = sup !== sup0 ? (sup0 ? " roto" : " roto") : "", nm = (sup0 ? "Piso" : "Techo") + rt;   // por posición; si se cruzó: "Piso roto"/"Techo roto"   // nivel 2 medio: línea media sólida; nivel 3 menor: fina punteada
      if (!v || (k && LY.get("key") && near(v, k.precio)) || inZone(v) || it.some((o) => (o.pr === 30 || o.pr === 40) && near(o.price, v))) continue;
      it.push({ price: v, color: `rgba(${sup ? NK_COL.soporte : NK_COL.resistencia},${n === 2 ? 0.65 : 0.4})`, w: n === 2 ? 1.8 : 1, dash: rt || n !== 2 ? [3, 4] : [], label: rt ? nm : sup ? "Piso" : "Techo", pr: n === 2 ? 40 : 30, tip: `${rt ? nm : sup ? "Piso" : "Techo"} ${NIVEL_TXT[n]} ${f0(v)}` });
    }
  }
  if (LY.get("lvl") && c) for (const x of c.niveles || []) it.push({ price: x.price, color: LVL_COL[x.kind] || "rgba(138,147,163,.3)", w: 1, dash: [2, 3], label: "", pr: 10, tip: String(x.label) });
  lp.items = it; lp.update();
}
const setLevels = () => rebuildLines();
function renderNivelClave(c) {
  const el = $("heroKey"), k = c && c.nivel_clave;
  if (!k) { el.hidden = true; el.textContent = ""; return; }
  const px = state.lastPrice || state.snap?.price, nk = nkInfo(k, px), rz = (k.razones || []).join(" + ");
  const d = px ? (k.precio / px - 1) * 100 : k.distancia_pct;
  el.hidden = false;
  el.className = `hero-key ${nk.tipo}${k.cerca ? " near" : ""}${nk.cruzado ? " broke" : ""}`;
  const tx = k.texto ? String(k.texto).replace(/-(?=\d)/g, "−") : `(${d >= 0 ? "+" : "−"}${Math.abs(d).toFixed(1)} %)${nk.cruzado ? " · el precio ya lo cruzó" : ""}`;   // texto coherente del servidor
  el.textContent = `${nkName(k, nk)} importante: $${fmt(k.precio, 0)} · ${tx}${rz ? " · " + rz : ""}${k.cerca && !nk.cruzado ? " · ¡cerca!" : ""}${nkStat(k)}`;
}

/* ---- aprendizaje (snapshot.aprendizaje): conteos reales de aciertos, sin porcentajes inventados ---- */
function renderLearn() {
  const el = $("heroLearn"), a = state.snap?.aprendizaje; if (!el) return;
  if (!a) { el.hidden = true; return; }
  const hr = state.tf === "1m" || state.tf === "5s" || state.tf === "15s" ? "5m" : state.tf === "5m" ? "15m" : "1h", NOMR = { "5m": "5 min", "15m": "15 min", "1h": "1 hora" };
  const parts = [], r = a.rango?.[hr], p = a.plan;
  if (r && r.n_reciente) parts.push(`Pronóstico ${NOMR[hr]}: el precio quedó dentro ${r.aciertos_recientes} de ${r.n_reciente} veces${r.factor && Math.abs(r.factor - 1) > 0.02 ? ` · se ${r.factor > 1 ? "ensanchó" : "estrechó"} ×${r.factor.toFixed(2)} para cumplir` : ""}`);
  const IC = { g1: "✓", g2: "✓✓", stop: "✗", expiro: "⏱" }, ul = (a.ultimos || []).filter((u) => IC[u.resultado]).slice(0, 8);
  if (ul.length) parts.push(`Últimos planes (reciente primero): ${ul.map((u) => IC[u.resultado]).join(" ")} (✓ llegó al objetivo · ✗ tocó el stop · ⏱ se acabó el tiempo)`);
  if (p) parts.push(p.n >= 30 ? `Planes: ${p.aciertos ?? "—"}/${p.n} ganadores${p.exp_R != null ? ` · ${p.exp_R >= 0 ? "+" : ""}${p.exp_R.toFixed(2)} R prom.` : ""}` : `Planes: aprendiendo ${p.n || 0}/30`);
  const cl = (k, nom) => { const c = a.calibracion?.[k]; if (!c) return;
    if (c.estado === "descalibrado") parts.push(`${nom}: en revisión (no se cumplía lo prometido, reentrenando)`);
    else if (c.n < 100) parts.push(`${nom}: aprendiendo ${c.n}/100`);
    else parts.push(`${nom}: acertó ${c.aciertos} de ${c.n} (prometía ~${Math.round(c.prob_media * 100)} %)`); };
  cl("tp1", "Prob. objetivo antes que stop"); cl("sem", "Semáforo");
  el.hidden = !parts.length; el.textContent = parts.length ? "Aprende de sus resultados · " + parts.join(" · ") : "";
}

/* ---- soportes 1-5m (snapshot.micro): cajas en la gráfica (prims.js) + línea en la tarjeta; solo con la gráfica en 1m/5m ---- */
function renderMicro() {
  const el = $("heroMicro"), z = state.snap?.micro?.[state.tf === "1m" ? "1m" : "5m"] || [], px = state.snap?.price;
  if (window.microRefresh) window.microRefresh();
  rebuildLines();
  if (!el) return;
  const mid = (x) => (x.desde + x.hasta) / 2, pct = (x) => (px >= x.desde && px <= x.hasta ? 0 : (px > x.hasta ? x.hasta : x.desde) / px * 100 - 100);
  const s = z.filter((x) => mid(x) <= px).sort((a, b) => Math.abs(mid(a) - px) - Math.abs(mid(b) - px))[0], r = z.filter((x) => mid(x) > px).sort((a, b) => Math.abs(mid(a) - px) - Math.abs(mid(b) - px))[0];
  if (!px || (!s && !r)) { el.hidden = true; el.textContent = ""; return; }
  const rg = (x) => `${fmt(x.desde, 0)}–${fmt(x.hasta, 0)} ${Math.abs(pct(x)) < 0.005 ? "(el precio está dentro)" : `(${pct(x) > 0 ? "+" : "−"}${Math.abs(pct(x)).toFixed(2)} %)`}`;
  el.hidden = false;
  el.textContent = `Piso más cercano: ${s ? rg(s) : "no hay cerca"} · Techo más cercano: ${r ? rg(r) : "no hay cerca"}`;
  const nt = document.createElement("small"); nt.className = "muted"; nt.style.cssText = "display:block;font-weight:400;opacity:.7"; nt.textContent = "Zonas de referencia: no está comprobado que el precio rebote en ellas más que al azar"; el.appendChild(nt);
}

/* ---- mi operación real (snapshot.account.lines): entrada, stop, objetivo, liquidación; capa "mypos" ---- */
function syncPosLines(lines) { state.posData = lines || state.posData || []; rebuildLines(); }
function paintPosToggle() { document.querySelectorAll(".posToggle input").forEach((i) => { i.checked = LY.get("mypos"); }); }
document.querySelectorAll(".posToggle input").forEach((i) => { i.onchange = () => LY.set("mypos", i.checked); });
paintPosToggle();
function applyLy() {   // aplica las capas que viven en app.js (las de tools.js escuchan LY por su cuenta)
  volume.applyOptions({ visible: LY.get("vol") });
  [ema9S, ema21S].forEach((x) => x.applyOptions({ visible: LY.get("ema") })); vwapS.applyOptions({ visible: LY.get("vwap") }); try { drawTrendInd(); } catch (e) { /* */ }
  paintPosToggle(); refreshMarkers(); renderMicro();
  if (typeof drawPred === "function") drawPred();
  if (window.rangeBand) window.rangeBand.update();
}
LY.on(() => applyLy());

function refreshMarkers() {
  if (!markersApi || !state.lastBar) return;
  const tf = TF_MS[state.tf];
  const ms = !LY.get("mark") ? [] : state.markers.filter((a) => a.dir !== 0 && (state.expert || a.type === "asistente")).map((a) => ({
    time: ct(a.t - (a.t % tf)), position: a.dir > 0 ? "belowBar" : "aboveBar", color: a.dir > 0 ? C.up : C.down,
    shape: a.dir > 0 ? "arrowUp" : "arrowDown", text: a.type === "asistente" ? (a.dir > 0 ? "LONG" : "SHORT") : a.horizon || "",
  })).sort((x, y) => x.time - y.time);
  markersApi.setMarkers(ms.concat(LY.get("sig") ? state.decMk || [] : [], LY.get("cambio") && window.cambioMk ? window.cambioMk() : []).sort((x, y) => x.time - y.time));
}


const TF_EXTRA = ["5s", "15s", "4h", "1d"];
function tfPaint(tf) {
  document.querySelectorAll("#tfs button[data-tf]").forEach((b) => b.classList.toggle("on", b.dataset.tf === tf));
  if (TF_EXTRA.includes(tf)) { $("tfExtra").hidden = false; $("tfMore").setAttribute("aria-expanded", "true"); }
}
$("tfs").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  if (b.id === "tfMore") { const x = $("tfExtra"); x.hidden = !x.hidden; b.setAttribute("aria-expanded", x.hidden ? "false" : "true"); return; }
  const tf = b.dataset.tf; if (!tf) return;
  tfPaint(tf); try { localStorage.setItem("tf", tf); } catch (e2) { /* */ }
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
  $("simBanner").hidden = s.mode !== "sim"; document.body.classList.toggle("sim", s.mode === "sim");
  const f = s.funding || {};
  $("funding").innerHTML = f.rate != null ? `<span style="color:${f.rate > 0.0003 ? C.down : f.rate < -0.0003 ? C.up : "inherit"}">${(f.rate * 100).toFixed(4)}%</span>` : "—";
  $("oi").textContent = s.oi ? `${fmt(s.oi, 0)} BTC` : "—";
  $("bookState").innerHTML = s.book?.synced ? `<span style="color:${C.up}">sincronizado</span>` : `<span style="color:${C.warn}">sincronizando</span>`;
  const fresh = s.feeds.filter((x) => /mercado/.test(x.name));
  const okLive = fresh.some((x) => x.connected && x.age_ms != null && x.age_ms < 10000) && !!s.book?.synced;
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

function onSnapshot(s) { state.snap = s; if (window.RT) RT.tick(s); if (typeof projUpdate === "function") projUpdate(); onSnapshotRender(s); if (s.heat) { state.heat.push({ ...s.heat, t: s.t, price: s.price }); if (state.heat.length > HEAT_COLS) state.heat.shift(); heatPush(); drawHeat(); } }
let r1hLines = [];
function rangoVivoTxt(h) {   // ¿se cumple el pronóstico? conteo real en vivo (feedback.rango_estado); antes de 30 resueltos, el dato de las pruebas históricas
  const r = state.snap?.aprendizaje?.rango?.[h];
  if (r && r.n_reciente >= 30) return `en vivo: acertó ${r.aciertos_recientes} de las últimas ${r.n_reciente}`;
  return `en pruebas acierta ~8 de 10 · revisando en vivo ${r ? r.n_reciente || 0 : 0}/30`;
}
function renderPronos(s) {   // pronóstico siempre visible, según la temporalidad de la gráfica (1m -> 5 y 15 min · 5m -> 15 y 30 min · resto -> 1 h)
  const el = $("pronos"), H = (s && s.rango && s.rango.horizontes) || {}, sem = s && s.semaforo;
  const hs = state.tf === "1m" || state.tf === "5s" || state.tf === "15s" ? ["5m", "15m"] : state.tf === "5m" ? ["15m", "30m"] : ["1h"];
  const okH = (h) => !!(H[h] && H[h].cierre && H[h].cierre.every((v) => v != null && v === v));
  const NOM = { "5m": "5 min", "15m": "15 min", "30m": "30 min", "1h": "1 hora" };
  for (const l of r1hLines) candles.removePriceLine(l);
  r1hLines = [];
  const h0 = hs.find(okH);
  if (h0 && LY.get("r1h")) for (const [v, t] of [[H[h0].cierre[4], NOM[h0] + " máx"], [H[h0].cierre[0], NOM[h0] + " mín"]])
    r1hLines.push(candles.createPriceLine({ price: v, color: "rgba(150,180,240,.55)", lineWidth: 1, lineStyle: 1, axisLabelVisible: true, title: t }));
  if (!el) return;
  const parts = hs.filter(okH).slice(0, 1).map((h) => `<b>Próx. ${NOM[h]}:</b> entre <b>$${fmt(H[h].cierre[0], 0)}</b> y <b>$${fmt(H[h].cierre[4], 0)}</b>`);
  if (parts.length) parts[parts.length - 1] += ` <span class="muted">(${rangoVivoTxt(hs.filter(okH)[0])})</span>`;
  if (sem && sem.prob != null) {
    const ver = ((state.snap && state.snap.aprendizaje && state.snap.aprendizaje.calibracion && state.snap.aprendizaje.calibracion.sem) || {}).mostrar !== false;
    const t = sem.color === "verde" ? "se moverá bastante" : sem.color === "rojo" ? "poco movimiento" : "movimiento normal";
    parts.push(`<b>15 min:</b> ${t}${ver ? ` <span class="muted" title="prob. calibrada de moverse más de ${(+(sem.umbral_pct || 0.25)).toFixed(2)} %">(${Math.round(sem.prob * 100)} %)</span>` : ""}`);
  }
  el.innerHTML = parts.length ? parts.join(" · ") + ` <span class="muted small">· no dice si sube o baja</span>` : `<span class="muted">Pronóstico: reuniendo datos…</span>`;
}
LY.on((k) => { if (k === "r1h" || k == null) renderPronos(state.snap); });
function onSnapshotRender(s) {
  try { renderAutoPlan(s.auto); } catch (e) { console.error(e); }
  renderHeader(s); try { renderLearn(); } catch (e) { /* */ } try { renderPronos(s); } catch (e) { console.error(e); }
  if (s.price === s.price && s.price != null) setPrice(s.price);
  renderHero(s);
  renderAccount(s.account);
  syncPosLines((s.account && s.account.lines) || []);
  if (s.signals && Object.keys(s.signals).length) {
    renderSignals(s.signals);
  }
  renderContext(s.contexto);
  renderNivelClave(s.contexto); renderMicro();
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

/* ---------------- setup de trading dibujado en la gráfica (🔮 Predecir): cajas verde/roja de web/js/position.js ---------------- */
const pred = { data: null, on: localStorage.getItem("predOn") === "1", seq: 0 };
function predPaint() {
  ["predBtn", "dirPredict"].forEach((id) => { const b = $(id); b.setAttribute("aria-pressed", pred.on ? "true" : "false"); b.classList.toggle("on", pred.on); });
  $("predClear").hidden = !pred.on;
}
function predClear() {
  pred.seq++; pred.on = false; pred.data = null; localStorage.removeItem("predOn");
  if (typeof PosTool !== "undefined") PosTool.clearSetup();
  $("predPanel").hidden = true; $("predPanel").innerHTML = ""; predPaint();
}
function drawPred() { if (typeof PosTool !== "undefined") PosTool.prim.update(); }   // las cajas se anclan a la hora: sobreviven al cambio de temporalidad
function predStatsTxt(st) { if (state.snap && state.snap.mode === "sim") return ""; return st && st.n ? `${st.aciertos} de ${st.n} planes llegaron al objetivo` : "aún sin historial"; }
async function predStats() {
  try { const st = await (await fetch("/api/predictions/stats")).json(); $("predStats").textContent = predStatsTxt(st); return st; } catch (e) { return null; }
}
function predBoxes(p) {
  const last = state.times.length ? state.times[state.times.length - 1] : ct(p.t);
  return (p.escenarios || []).filter((e) => e.operable).map((e) => ({
    side: e.dir, entry: e.entry, sl: e.stop, tp: e.tp1, tp2: e.tp2, t: last, dash: e.tipo !== "ahora", id: e.id,
    head: e.tipo === "si rompe" ? `Si rompe ${fmt(e.trigger, 0)} →` : e.tipo === "retroceso" ? "Entrar (espera el retroceso)" : "Entrar",
    tag: e.tecnico ? "setup técnico" : null, zona: e.zona,
    rs: { stop: (e.stop_reason || "").replace(/ \+ margen$/, ""), tp1: (e.tp_reasons || [])[0], tp2: (e.tp_reasons || [])[1] } }));
}
/* el panel de Predecir envejece: muestra su antigüedad y se marca "caducado" si el precio cruzó su stop/objetivo o se alejó de la entrada;
   si apunta a la dirección contraria al plan de Analizar, solo se dibuja el de Analizar y aquí se remite a él */
function predEst(p) {
  const e = (p.escenarios || []).find((x) => x.operable), px = state.lastPrice;
  const mins = Math.max(0, Math.floor((Date.now() - (p.creado_ms || p.t)) / 60000)), age = mins < 1 ? "hace segundos" : mins < 60 ? `hace ${mins} min` : `hace ${Math.floor(mins / 60)} h ${mins % 60} min`;
  let stale = "";
  if (e && px) {
    const risk = Math.abs(e.entry - e.stop);
    if ((e.dir > 0 && px <= e.stop) || (e.dir < 0 && px >= e.stop)) stale = "el precio ya cruzó su stop";
    else if (e.tp1 && ((e.dir > 0 && px >= e.tp1) || (e.dir < 0 && px <= e.tp1))) stale = "el precio ya pasó su objetivo";
    else if (e.tipo === "ahora" && risk > 0 && Math.abs(px - e.entry) > risk) stale = "el precio se alejó de la entrada";
  }
  if (p.estado === "caducado") stale = p.estado_motivo || stale || "ya no está vigente";
  const pd = plan.data && plan.data.modo !== "condicional" ? plan.data.dir : 0;
  return { e, age, stale, otro: p.conflicto_con_analizar === true || (p.conflicto_con_analizar == null && !!(e && pd && e.dir && e.dir !== pd)) };
}
function predPanel(p) {
  const el = $("predPanel"), st = p.stats, z = predEst(p);
  if (z.otro) {
    el.innerHTML = `<div class="pp-h"><b>Plan</b> <span class="muted">${esc(z.age)}</span></div><p class="muted">Apunta en dirección contraria al plan de Analizar: en la gráfica solo se muestra el de Analizar. Ver plan de Analizar.</p>`;
    el.hidden = false; return;
  }
  const lines = (p.texto || []).map((t) => `<p>${esc(t)}</p>`).join("");
  const nota = (p.escenarios || []).filter((e) => e.tecnico).map(() => `<p class="tag-note">Plan técnico (sin confirmación de tendencia).</p>`).join("");
  const sx = predStatsTxt(st);
  el.innerHTML = `<div class="pp-h"><b>Plan</b> <span class="muted">${esc(p.dir)} · ${esc(hhmmss(p.t).slice(0, 5))} · ${esc(z.age)}</span>${z.stale ? ` <span class="pp-old">caducado</span>` : ""}</div>${z.stale ? `<p class="pp-oldwhy">Caducado: ${esc(z.stale)}. Pulsa «Analizar ahora» para uno nuevo.</p>` : ""}
    <div class="${z.stale ? "pp-dim" : ""}">${nota}${lines}</div>${sx ? `<p class="muted pp-st">Historial real: ${esc(sx)}</p>` : ""}`;
  el.hidden = false;
}
setInterval(() => { if (pred.data && pred.on) predPanel(pred.data); }, 10000);
async function predict(restore) {
  const my = ++pred.seq;
  if (!restore && document.body.classList.contains("expert") && !document.querySelector('.grid > .card[data-pane="chart"].show') && matchMedia("(max-width:720px)").matches) showTab("chart");
  if (!restore && matchMedia("(max-width:720px)").matches && !state.expert) document.getElementById("chart").scrollIntoView({ block: "start", behavior: "smooth" });
  if (TF_MS[state.tf] < 36e5) await loadChart("1h");   // las cajas cubren ~36 h: se ven proporcionadas en 1h
  tfPaint(state.tf);
  let p;
  try { p = await (await fetch("/api/prediction")).json(); } catch (e) { return; }
  if (my !== pred.seq) return;   // se pulsó Borrar/Predecir de nuevo mientras cargaba
  if (!p.disponible) { if (!restore) toast({ title: "Predicción", text: p.motivo || "Sin datos suficientes." }); return; }
  pred.data = p; pred.on = true; localStorage.setItem("predOn", "1"); LY.set("pred", true);
  PosTool.setSetup(predBoxes(p));   // cada pulsación reemplaza la anterior
  predPanel(p); predPaint();
  if (p.stats) $("predStats").textContent = predStatsTxt(p.stats);
  try {
    const i0 = idxOfSec(state.times[state.times.length - 1]), ahead = Math.round(36 * 3600 / (TF_MS[state.tf] / 1000));
    chart.timeScale().setVisibleLogicalRange({ from: i0 - Math.max(30, ahead), to: i0 + ahead + 3 });
  } catch (e) { /* */ }
}
// Predecir alterna: primera pulsación dibuja, segunda quita todo
const predToggle = () => (pred.on ? (predClear(), chart.timeScale().scrollToRealTime()) : predict());
$("predBtn").onclick = predToggle; $("dirPredict").onclick = predToggle;
$("predClear").onclick = () => { predClear(); try { chart.timeScale().scrollToRealTime(); } catch (e) { /* */ } };
predPaint(); predStats();

/* ---------------- "Analizar ahora": plan concreto 1m/5m calculado al pulsar (POST /api/analizar); queda fijo hasta nueva pulsación ---------------- */
const plan = { data: null, sig: "", busy: false };
const PL_ESTADO = { invalidado: "Plan invalidado: se rompió su nivel", caducado: "Plan caducado", esperando: "Esperando que el precio llegue a la entrada", abierto: "Entrada tocada: plan en curso", obj1: "Ganancia 1 alcanzada", obj2: "Ganancia 2 alcanzada",
  stop: "Plan anterior: el precio tocó el stop", cancelado: "Plan anterior cancelado (se activó el otro lado)" };
const planSig = (p) => `${p.id}|${(p.escenarios || []).map((e) => e.estado).join(",")}`;
function planBoxes(p) {
  return (p.escenarios || []).filter((e) => e.estado !== "cancelado").map((e) => ({
    side: e.dir, entry: e.entry, sl: e.stop, tp: e.tp1, tp2: e.tp2, t: ct(p.t), dash: e.estado === "esperando", est: e.estado, id: "plan", qty: e.tamano && e.tamano.ok ? e.tamano.qty_btc : 0,
    head: e.condicion ? `${e.dir > 0 ? "Si rompe" : "Si pierde"} ${fmt(e.trigger, 0)} →` : e.tipo === "límite" ? "Entrar (límite)" : "Entrar",
    rs: { stop: e.stop_reason, tp1: (e.tp_reasons || [])[0], tp2: (e.tp_reasons || [])[1] } }));
}
function planEsc(e) {
  const pc = (v) => pctS(tradePct(e.dir, e.entry, v)), cls = e.dir > 0 ? "long" : "short";
  const t = (c, lb, v) => `<div class="tile ${c}"><label>${lb}</label><b>$${fmt(v, 0)}</b><small>${pc(v)}</small></div>`;
  const u = e.tamano && e.tamano.ok ? e.tamano : null;
  return `<div class="pc-esc ${cls}${e.estado === "cancelado" ? " off" : ""}">
    ${e.condicion ? `<div class="pc-cond"><b>${e.dir > 0 ? "Comprar" : "Vender"}: ${esc(e.condicion)}</b></div>` : ""}
    <div class="plan">${t("", e.tipo === "límite" ? "Entrar (límite)" : e.condicion ? "Entrar (al romper)" : "Entrar (ahora)", e.entry)}${t("stop", "Salir si pierde", e.stop)}${t("tp", "Ganancia 1", e.tp1)}${t("tp", "Ganancia 2", e.tp2)}</div>
    <p class="pc-rr">Tras comisiones, ganas <b>${e.rr1.toFixed(1)}</b> por cada 1 que arriesgas (ganancia 1) o <b>${e.rr2.toFixed(1)}</b> (ganancia 2) · pérdida máxima −${e.riesgo_pct.toFixed(2)} % · comisiones ${e.costo_pct.toFixed(2)} %</p>
    ${u ? `<p class="pc-size">Tamaño: <b>${u.qty_btc} BTC</b> · margen $${fmt(u.margen_usdt, u.margen_usdt < 100 ? 2 : 0)} ×${fmt(u.apalancamiento, 0)} · pierdes ${$m(-Math.abs(u.perdida_usdt))} · ganas ${$m(Math.abs(u.ganancia_usdt), 2, true)}${u.sin_cuenta ? " <span class='muted'>(por cada 100 USDT)</span>" : ""}</p>` : ""}
    ${e.prob ? `<p class="pc-prob">Probabilidad de llegar a ganancia 1 en 1 h: <b>${e.prob.p_obj1} %</b> · de tocar la salida por pérdida: <b>${e.prob.p_stop} %</b> <span class="muted">(calibrado)</span></p>` : ""}
    <p class="muted small">Salida: ${esc(e.stop_reason)} · Ganancia 1: ${esc(e.tp_reasons[0])} · Ganancia 2: ${esc(e.tp_reasons[1])}</p></div>`;
}
/* seguimiento honesto del abanico: guarda cada proyección mostrada (1 h) y, al cumplirse, anota si el precio cayó dentro; solo conteo real */
const RT = (() => {
  const KEY = "rangeLog1", HM = 36e5; let L = []; try { L = JSON.parse(localStorage.getItem(KEY) || "[]") || []; } catch (e) { L = []; }
  return {
    tick(s) {
      const h = s.rango && s.rango.horizontes && s.rango.horizontes["1h"], px = s.price; if (!px) return;
      const now = s.t || Date.now(); let ch = false;
      for (const e of L) if (e.ok == null && now >= e.t + HM) { e.ok = now - (e.t + HM) < 3e5 ? (px >= e.lo && px <= e.hi ? 1 : 0) : -1; ch = true; }
      const last = L[L.length - 1];
      if (h && h.cierre && typeof fanOn === "function" && fanOn() && (!last || now - last.t >= 3e5)) { L.push({ t: now, lo: h.cierre[0], hi: h.cierre[4], ok: null }); ch = true; }
      if (ch) { L = L.filter((e) => e.ok !== -1 && now - e.t < 7 * 864e5).slice(-300); try { localStorage.setItem(KEY, JSON.stringify(L)); } catch (e) { /* */ } }
    },
    stats() { const d = L.filter((e) => e.ok === 1 || e.ok === 0).slice(-50); return { n: d.length, k: d.filter((e) => e.ok === 1).length }; },
  };
})();
window.RT = RT;
function projTxt() {   // línea de la tarjeta del plan
  const s = state.snap, h = s && s.rango && s.rango.horizontes && s.rango.horizontes["1h"]; if (!h || !h.cierre) return "";
  const st = RT.stats();
  return `En 1 hora el precio probablemente estará entre <b>$${fmt(h.cierre[0], 0)}</b> y <b>$${fmt(h.cierre[4], 0)}</b> <span class="muted">(calibrado con 6 años; no indica dirección)</span>${[13, 14].includes(new Date().getUTCHours()) ? `<br><span class="muted small">⚠ A esta hora (apertura de EE. UU.) el rango de 1 h acertó solo ~70 % en los últimos 12 meses (normal ~80 %).</span>` : ""}${st.n ? `<br><span class="muted small">Aciertos del rango (últimas ${st.n}): ${st.k}/${st.n}</span>` : ""}`;
}
function projUpdate() { const el = $("planProy"); if (!el) return; const t = projTxt(); el.innerHTML = t; el.hidden = !t; }
const VALE = { "sí": ["ok", "Sí"], justo: ["mid", "Justo"], no: ["bad", "No"] };
function planFrase(p) {   // frase llana del servidor; en condicional se parte en líneas
  const parts = String(p.frase || p.titular || "").replace(/ ?\((pierdes|ganas) ~?-?\$[\d.,]+\)/g, "").split(/ (?=Si compras: |Si vendes: )/);   // sin montos en $ (lo pidió el usuario)
  return parts.map((x, i) => `<p class="${i ? "pc-sub" : "pc-main"}">${esc(x)}</p>`).join("");
}
const SEM = { verde: ["ok", "🟢", (r) => `Hay movimiento: en 15 min el precio suele moverse ~${(+r.rango_esp_pct).toFixed(2)} % (cubre comisiones)`],
  ambar: ["mid", "🟡", () => "Movimiento justo"], rojo: ["bad", "🔴", () => "Mercado lento: las comisiones se comerían la ganancia"] };
function semChip(r) {
  const c = r && SEM[r.color]; if (!c) return "";
  return `<div class="pc-chips"><span class="chip ${c[0]}">${c[1]} ${esc(c[2](r))}</span></div>`;
}
function calOk(k) { return (state.snap?.aprendizaje?.calibracion?.[k]?.estado) !== "descalibrado"; }   // false = % que no se cumple: se oculta
function semDet(r) {
  if (!r || !SEM[r.color]) return "";
  return `<p class="pc-sub small">Recorrido a 15 min: prob. calibrada de que el rango supere ${(+r.umbral_pct).toFixed(2)} %: <b>${calOk("sem") ? Math.round(r.prob * 100) + " %" : "en revisión"}</b> · rango esperado ~${(+r.rango_esp_pct).toFixed(2)} % · validación fuera de muestra: ${r.n_oos} casos (hasta ${esc(r.oos_hasta || "—")}), AUC ${r.auc_oos ? (+r.auc_oos).toFixed(2) : "—"}. No indica dirección.</p>`;
}
/* "Qué tan confiable es": solo cifras medidas (docs/research/rango.md, resultados_reales.md, tendencia.md) y conteos en vivo; sin dato, no se muestra */
function planConf(best) {
  const a = state.snap?.aprendizaje || {}, L = [], pt = best?.desde_aqui?.prob_tp1, au = +state.snap?.semaforo?.auc_oos;
  const rg = a.rango?.["1h"], rgv = rg && rg.n ? ` · en vivo: ${Math.round((rg.cobertura_reciente || 0) * rg.n)} de ${rg.n}` : "";
  L.push(`<li><b>Rango de 1 h:</b> acierta ~80 % en pruebas de 6 años${rgv}</li>`);
  if (pt && pt.calibracion_error_pp != null) { const c = a.calibracion?.tp1, cv = c && c.n ? ` · en vivo: acertó ${c.aciertos} de ${c.n}` : "";
    L.push(`<li><b>Objetivo antes que stop:</b> error de ±${fmt(pt.calibracion_error_pp, 0)} pp${cv}</li>`); }
  const pl = a.plan, pv = pl && pl.n ? ` · en vivo: ${pl.aciertos ?? "—"} de ${pl.n} planes ganados` : "";
  L.push(`<li><b>Dirección (sube/baja):</b> sin ventaja comprobada; en pruebas con 6 años no supera al azar${pv}</li>`);
  const hs = plan.data?.historial_scalp;   // cifras medidas en el periodo de confirmación (docs/research/scalping.md)
  if (hs && hs.n) L.push(`<li><b>Planes rápidos:</b> en pruebas con ${esc(hs.periodo)}, planes así tocaron el objetivo ${Math.round(hs.toca_obj1_pct / 10)} de cada 10 veces; el resto, stop o nada${hs.exp_r_neta < 0 ? " (en promedio pierden tras comisiones)" : ""}</li>`);
  if (au > 0) L.push(`<li><b>Semáforo:</b> distingue bien cuándo habrá movimiento (${au.toFixed(2)} de 1)</li>`);
  return `<div class="pc-conf"><b>Qué tan confiable es</b><ul>${L.join("")}</ul></div>`;
}
function planRender() {
  const p = plan.data, el = $("planCard"), btn = $("analyzeBtn");
  btn.textContent = plan.busy ? "Analizando…" : p && p.modo !== "posicion" && p.vigente !== false && !p.no_entres ? "Revisar mi plan (fijo)" : p ? "Analizar de nuevo" : "Analizar ahora"; btn.disabled = plan.busy;
  $("planHint").hidden = !!p;
  if (!p) { el.hidden = true; return; }
  if (p.modo === "posicion" && p.guia) {   // tienes posición abierta: solo guía para ELLA (analizar.guia_posicion)
    const g = p.guia, c = g.accion === "salir" ? "short" : g.side > 0 ? "long" : "short";
    el.hidden = false; el.className = `plancard ${c}`;
    el.innerHTML = `<div class="pc-new">${esc(p.modo_titulo)}</div><div class="pc-top"><span>Analizado a las <b>${new Date(p.t).toTimeString().slice(0, 8)}</b> · BTC $${fmt(p.price, 0)}</span></div>
      <div class="pc-dir ${c}">${esc(p.titular)}</div>${planFrase(p)}${planConf(null)}`;
    return;
  }
  const cls = p.modo === "condicional" ? "cond" : p.dir > 0 ? "long" : "short", fin = (p.escenarios || []).find((e) => ["stop", "obj1", "obj2", "invalidado", "caducado"].includes(e.estado));
  const hora = new Date(p.t).toTimeString().slice(0, 8), fc = "";
  const v = p.vale_motivo ? ["bad", "No vale la pena (mercado lento)"] : ({ ok: ["ok", "Vale la pena"], mid: ["mid", "Justo"], bad: ["bad", "No vale la pena"] })[(VALE[p.vale] || VALE.no)[0]];
  const best = p.escenarios.reduce((a, b) => (b.rr1 > a.rr1 ? b : a)), rrb = best.rr1, fz = p.modo === "condicional" ? "sin dirección clara" : p.fuerza, bu = best.tamano && best.tamano.ok ? best.tamano : null;
  const md = (x) => $m(Math.abs(x), Math.abs(x) >= 10 ? 0 : 2);
  const da = best.desde_aqui, vv = da && da.vale_actual ? ({ "sí": "ok", justo: "mid", no: "bad" })[da.vale_actual] : null;
  if (vv && !p.vale_motivo) { v[0] = vv; v[1] = vv === "ok" ? "Vale la pena" : vv === "mid" ? "Justo" : "No vale la pena"; }   // con el precio de AHORA (el original queda congelado)
  const pxn = state.lastPrice || p.price, dm = (pct) => { const x = bu ? bu.qty_btc * pxn * pct / 100 : 0; return $m(Math.abs(x), Math.abs(x) >= 10 ? 0 : 2); };
  const gp = da && bu ? `Desde el precio de ahora: ganas ${dm(da.gana_tp1_pct)} si sale bien · pierdes ${dm(da.pierde_stop_pct)} si sale mal`
    : da ? `Desde el precio de ahora: ganas ${pctS(da.gana_tp1_pct)} si sale bien · pierdes ${pctS(-da.pierde_stop_pct)} si sale mal`
    : bu ? `Ganas ${md(bu.ganancia_usdt)} si sale bien · pierdes ${md(bu.perdida_usdt)} si sale mal${bu.sin_cuenta ? ` <small class="muted">(con 100 USDT)</small>` : ""}` : `Ganas ${rrb.toFixed(1)} por cada 1 que arriesgas`;
  const pt = (da && da.prob_tp1) || null, ptTxt = pt && pt.prob != null ? `<p class="pc-gp muted small">Prob. de tocar objetivo 1 antes que el stop (próx. ${pt.horizonte_min} min): <b>${calOk("tp1") ? Math.round(pt.prob * 100) + " %" : "en revisión"}</b> · histórico calibrado, error ±${fmt(pt.calibracion_error_pp, 0)} pp${pt.aprox ? " (aprox.)" : ""} <span title="${esc(pt.fuente || "")}">(no predice la dirección)</span></p>` : "";
  const fu = p.fuertes || {}, fuTxt = `Piso importante: <b>${fu.soporte ? "$" + fmt(fu.soporte, 0) : "no hay cerca"}</b> · Techo importante: <b>${fu.resistencia ? "$" + fmt(fu.resistencia, 0) : "no hay cerca"}</b>`;
  el.hidden = false; el.className = `plancard ${cls}${fin ? " fin" : ""}`;
  el.innerHTML = `${state.hasPos ? `<div class="pc-new">Plan para una operación NUEVA <small class="muted">(no cambia la que ya tienes abierta)</small></div>` : ""}${p.modo_titulo ? `<div class="pc-new">${esc(p.modo_titulo)}</div>` : ""}<div class="pc-top">${p.modo !== "posicion" && p.vigente !== false && !p.no_entres ? `<button id="planForce" type="button" class="btn ghost" style="float:right;min-height:30px;padding:0 10px">Plan nuevo</button>` : ""}<span>Analizado a las <b>${hora}</b> · <span id="planAge"></span> · BTC $${fmt(p.price, 0)}</span></div>
    <div class="pc-dir ${v[0] === "bad" && p.modo !== "condicional" ? "" : cls}">${p.no_entres ? `NO ENTRES <small class="muted">(en ${p.vida_min || 30} min el objetivo realista no paga comisiones)</small>` : p.modo === "condicional" ? "ESPERAR" : v[0] === "bad" ? `NO ENTRES <small class="muted">(${p.dir > 0 ? "long" : "short"}: ganas poco para lo que arriesgas)</small>` : p.dir > 0 ? "COMPRAR (LONG)" : "VENDER (SHORT)"}</div>
    ${semChip(p.recorrido)}
    ${planFrase(p)}
    <div class="pc-chips"><span class="chip ${v[0]}">${{ ok: "🟢", mid: "🟡", bad: "🔴" }[v[0]]} <b>${v[1]}</b></span>
      <span class="chip">Confianza: <b>${esc(fz)}</b></span></div>

    ${ptTxt}
    <div class="pc-state">${esc(fin ? (PL_ESTADO[fin.estado] || fin.estado) + ` (${fin.dir_name})` : p.estado === "abierto" ? PL_ESTADO.abierto : PL_ESTADO.esperando)}</div>${p.aviso_estado ? `<div class="msg riesgo">${esc(p.aviso_estado)}</div>` : ""}
    <p class="pc-fuertes">${fuTxt}</p>
    <p class="pc-proy" id="planProy" hidden></p>
    ${planConf(best)}
    <details class="pc-det"><summary>Ver detalles</summary>
      ${semDet(p.recorrido)}
      ${p.escenarios.map((e) => planEsc(e)).join("")}
      <ul class="pc-why">${(p.razones || []).map((r) => `<li>${esc(r)}</li>`).join("")}</ul>
      ${(p.advertencias || []).map((w) => `<p class="pc-warn">${esc(w)}</p>`).join("")}</details>
    <p class="pc-aviso muted small">Sin ventaja comprobada: el plan limita la pérdida, no predice.</p>`;
  projUpdate(); planAge();
}
function planAge() {
  const el = $("planAge"); if (!el || !plan.data) return;
  const m = Math.floor((Date.now() - plan.data.t) / 60000); el.textContent = m < 1 ? "hace segundos" : `hace ${m} min`;
}
function planSet(p, fresh) {
  plan.data = p; plan.sig = planSig(p); planRender();
  if (typeof PosTool !== "undefined") PosTool.setSetup(planBoxes(p), "plan");
  if (fresh) { LY.set("analisis", true); planFocus(); }
  if (pred.data && pred.on) predPanel(pred.data);
}
function planFocus() {   // escala: entrada, stop y obj. 1 dentro de la vista, última vela a ~55 % del ancho, y scroll suave a la gráfica
  try {
    const i0 = idxOfSec(state.times[state.times.length - 1]);   // vista fija: últimas ~60 velas + espacio para el plan (antes 36 h de velas: zoom enorme en 1m)
    chart.priceScale("right").applyOptions({ autoScale: true });
    chart.timeScale().setVisibleLogicalRange({ from: i0 - VISTA_VELAS, to: i0 + 12 });
    $("chart").scrollIntoView({ behavior: "smooth", block: "center" });
  } catch (e) { /* */ }
}
function planSync(p) {
  if (planSig(p) === plan.sig || plan.busy) return;
  if (p.auto && p.id !== plan.data?.id) toast({ title: "Plan nuevo automático", text: "La app encontró un plan que, con datos calibrados, cubre comisiones." });
  planSet(p, false);
}
function renderAutoPlan(a) {   // decisión automática del motor (autoplan.py, regla P_seg): el usuario no tiene que pulsar nada
  const el = $("autoPlan"); if (!el) return;
  if (!a || !a.motivo) { el.hidden = true; return; }
  const ico = { vigente: "🟢", nuevo: "✅", no_entres: "⛔", posicion: "📌" }[a.estado] || "•";
  const tit = { vigente: "Plan vigente", nuevo: "Plan nuevo automático", no_entres: "NO ENTRES", posicion: "Posición abierta" }[a.estado] || "";
  el.hidden = false; el.className = `autoplan ${a.estado || ""}`;
  el.innerHTML = `${ico} <b>${esc(tit)}</b> · ${esc(a.motivo)} <span class="muted small">· decide sola cada 5 min, con reglas probadas en datos reales</span>`;
}   // el servidor lleva el seguimiento de stop/objetivo
async function analyze(forzar) {
  if (plan.busy) return;
  plan.busy = true; planRender();
  try {
    const p = await (await fetch("/api/analizar" + (forzar === true ? "?forzar=1" : ""), { method: "POST" })).json();
    if (p.mantenido) toast({ title: "Plan fijo", text: "Tu plan sigue vigente: la entrada, el stop y el objetivo no se mueven hasta que se toque uno o caduque. Para otro distinto usa «Plan nuevo»." });
    if (!p.disponible) toast({ title: "Analizar ahora", text: p.motivo || "Aún no hay datos del mercado." }); else planSet(p, true);
  } catch (e) { toast({ title: "Analizar ahora", text: "No se pudo conectar con el servidor." }); }
  plan.busy = false; planRender();
}
$("analyzeBtn").onclick = () => analyze(false);
document.addEventListener("click", (ev) => { if (ev.target && ev.target.id === "planForce") analyze(true); });
setInterval(planAge, 20000);

/* ---- tarjeta principal única: snapshot.decision si existe; si no, advice + direccion (modo anterior) ---- */
const numv = (...v) => { for (const x of v) if (x != null && x !== "" && isFinite(+x)) return +x; return null; };
const joinTxt = (v) => (Array.isArray(v) ? v.filter(Boolean).join(" · ") : v || "");
function normDecision(s) {
  const d = s.decision; if (!d || typeof d !== "object") return null;
  const act = String(d.accion || d.action || "").toUpperCase(), map = { COMPRAR: "LONG", VENDER: "SHORT", ESPERA: "ESPERAR", ATENTO: "VIGILAR", CERRAR: "SALIR" };
  const st = d.setup || {}, ob = st.objetivos || st.targets || [], since = numv(d.desde_ms, d.since_ms, st.desde_ms);
  const hasSetup = numv(st.entrada, st.entry) != null || numv(st.stop) != null;
  return { action: map[act] || act || "ESPERAR", since, sinceTxt: typeof d.desde === "string" ? d.desde : "", head: d.titular || d.headline || "",
    setup: hasSetup ? { entry: numv(st.entrada, st.entry), stop: numv(st.stop), tp1: numv(st.tp1, st.objetivo1, ob[0] && (ob[0].precio || ob[0])), tp2: numv(st.tp2, st.objetivo2, ob[1] && (ob[1].precio || ob[1])) } : null,
    cambia: joinTxt(d.cambia_si || d.cambia || d.invalidacion), razones: [].concat(d.razones || d.reasons || []), usdt: st.usdt || null, wait: d.estado === "vigilar" || !!d.tentativo };
}
function hhmm(ms) { const t = new Date(ms); return `${p2(t.getHours())}:${p2(t.getMinutes())}`; }
function renderAuto(s) {
  const el = $("autoImp"), a = s.automejora; if (!el) return;
  if (!a || a.estado === "apagado") { el.hidden = true; return; }
  const d = a.ultimo ? new Date(a.ultimo) : null, f = d && !isNaN(d) ? d.toLocaleDateString("es-MX", { day: "numeric", month: "short" }).replace(".", "") : null;
  el.hidden = false; el.textContent = `Se mejora solo: ${a.estado}${f ? ` (última revisión ${f})` : ""}`;
}
function renderHero(s) {
  renderAuto(s);
  if (s.analisis && s.analisis.disponible) planSync(s.analisis);
  const a = s.advice, dr = s.direccion, dec = normDecision(s);
  if (!dec && !(a && a.action)) return;
  const prev = state.advice; if (a && a.action) state.advice = a;
  let act, since, setup, cambia, why, usdt, tent;
  if (dec) {
    act = dec.action; since = dec.since; setup = dec.setup; cambia = dec.cambia; usdt = dec.usdt; tent = act === "VIGILAR" || dec.wait; why = dec.razones.map(String);
    if (a && a.action === act && a.plan && !setup) setup = { entry: a.plan.entry, stop: a.plan.stop, tp1: a.plan.tp1, tp2: a.plan.tp2 };
  } else {
    act = a.action; tent = act === "VIGILAR"; const p = a.plan;
    setup = p && ["LONG", "SHORT", "VIGILAR"].includes(act) ? { entry: p.entry, stop: p.stop, tp1: p.tp1, tp2: p.tp2 } : null;
    since = dr && dr.dir_code ? dr.since_ms : null;
    cambia = dr && dr.invalidation ? `${dr.dir_code > 0 ? "baja" : "sube"} de $${fmt(dr.invalidation, 0)}` : "";
    why = [a.reason].concat(a.why || []).filter(Boolean).map(String).concat((a.blocks || []).map((b) => "⏸ " + b));
  }
  const side = act === "LONG" ? "long" : act === "SHORT" ? "short" : null; if (side) calc.side = side;
  const [cls, word] = { LONG: ["long", "LONG"], SHORT: ["short", "SHORT"], SALIR: ["exit", "CERRAR"] }[act] || [tent ? "watch" : "wait", "ESPERAR"];
  const dirn = cls === "long" || cls === "short";
  const sinceTxt = since && dirn ? `desde ${hhmm(since)}` : dec && dec.sinceTxt && dirn ? dec.sinceTxt : tent ? "atento: aún no entres" : "";
  $("heroAction").className = `action ${cls}`;
  $("heroAction").innerHTML = `${word}${sinceTxt ? `<small>${esc(sinceTxt)}</small>` : ""}`;
  $("heroHead").textContent = (dec ? dec.head : a.headline) || ""; $("heroHead").hidden = !$("heroHead").textContent;
  $("autoTxt").textContent = ($("heroHead").textContent || word) + (sinceTxt && dirn ? ` (${sinceTxt})` : "");
  if (a) {
    const v = a.validated || {};
    $("valBadge").className = `vbadge xp ${v.ok ? "ok" : ""}`; $("valBadge").textContent = v.ok ? "✓ Comprobado en histórico" : "En prueba · practica sin dinero"; $("valBadge").title = v.note || "";
    const pn = $("heroPnl");
    if (a.state === "activa" && a.pnl_pct != null) { pn.hidden = false; pn.textContent = `${a.pnl_pct >= 0 ? "+" : ""}${a.pnl_pct.toFixed(2)}%`; pn.style.color = a.pnl_pct >= 0 ? C.up : C.down; } else pn.hidden = true;
    const cf = a.confidence;
    $("heroConf").hidden = !cf || a.action === "ESPERAR";
    if (cf) $("heroConf").innerHTML = `<div class="lab"><span>Fuerza de la señal: <b>${cf.label}</b></span><span>${cf.score}/100</span></div>
      <div class="bar"><i style="width:${cf.score}%"></i></div><div class="lab" style="margin-top:4px"><span>${esc(cf.note)}</span></div>`;
    const NAME = { "1m": "1 min", "5m": "5 min", "15m": "15 min", "1h": "1 hora", "4h": "4 horas", "1d": "1 día" };
    $("hzChips").innerHTML = Object.entries(a.horizons || {}).map(([h, x]) => {
      const c = x.bias === "alcista" ? "up" : x.bias === "bajista" ? "down" : "flat", ar = c === "up" ? "▲" : c === "down" ? "▼" : "■";
      return `<div class="hzc ${c}" title="${x.bias} ${x.intensity}/100"><b>${ar}</b>${NAME[h] || h}</div>`;
    }).join("");
  }
  const pl = $("heroPlan"), tile = (cl, lb, v) => (v == null ? "" : `<div class="tile ${cl}"><label>${lb}</label><b>$${fmt(v, 0)}</b></div>`);
  pl.hidden = !setup; pl.classList.toggle("dim", !!tent);
  if (setup) pl.innerHTML = tile("", "Entrar", setup.entry) + tile("stop", "Salir si pierde", setup.stop) + tile("tp", "Ganancia 1", setup.tp1) + tile("tp", "Ganancia 2", setup.tp2);
  renderDist(setup, side, tent);
  $("heroChange").hidden = !cambia; $("heroChange").innerHTML = cambia ? `<b>Cambia si…</b> ${esc(cambia)}` : "";
  $("heroWhy").hidden = !why.length; $("whyList").innerHTML = why.map((w) => `<li${w.startsWith("⏸") ? ' class="block"' : ""}>${esc(w)}</li>`).join("");
  renderAutoSize(usdt);
  if (!prev || (a && (prev.action !== a.action || JSON.stringify(prev.plan) !== JSON.stringify(a.plan)))) setLevels(state.snap?.signals?.["15m"]);
}
/* distancia a stop/objetivos desde el precio actual (signo en el sentido de la operación: stop = pérdida, objetivo = ganancia) */
function renderDist(setup, side, tent) {
  const el = $("heroDist"), px = state.lastPrice, d = side === "long" ? 1 : side === "short" ? -1 : 0;
  if (!setup || !d || !px || setup.stop == null || tent) { el.hidden = true; return; }
  const pc = (v) => pctS(tradePct(d, px, v));
  const e = setup.entry ?? px, risk = Math.abs(e - setup.stop);
  const rr = (t) => (risk > 0 ? `ganas ${(Math.abs(t - e) / risk).toFixed(1)} por cada 1 que arriesgas` : "");
  let h = `<span class="dn">Stop $${fmt(setup.stop, 0)} (${pc(setup.stop)})</span>`;
  if (setup.tp1 != null) h += `<span class="up">Objetivo 1 $${fmt(setup.tp1, 0)} (${pc(setup.tp1)}) · ${rr(setup.tp1)}</span>`;
  if (setup.tp2 != null) h += `<span class="up">Objetivo 2 $${fmt(setup.tp2, 0)} (${pc(setup.tp2)}) · ${rr(setup.tp2)}</span>`;
  el.innerHTML = h; el.hidden = false;
}
/* cuenta regresiva al próximo cierre de vela de 15 m (la decisión solo se revisa ahí) + aviso de datos viejos */
function tickNext() {
  const t = Date.now(), left = 900000 - (t % 900000), m = Math.floor(left / 60000), s = Math.floor((left % 60000) / 1000);
  const el = $("heroNext"); if (el) el.textContent = `se revisa en ${p2(m)}:${p2(s)}`;
  const sb = $("staleBanner"); if (!sb) return;
  const age = (t - lastMsgAt) / 1000, blk = ((state.snap && state.snap.advice && state.snap.advice.blocks) || []).find((b) => /retraso|sin datos|frescos/i.test(b));
  let msg = "";
  if (age > 10) msg = `Sin conexión con el servidor hace ${Math.floor(age)} s: los precios y la señal mostrados pueden estar desactualizados. No operes con ellos.`;
  else if (blk) msg = `Datos del mercado atrasados: ${esc(blk)}`;
  sb.hidden = !msg; sb.innerHTML = msg;
}
setInterval(tickNext, 1000);
/* historial de señales (track record real) y flechas de entradas/salidas pasadas */
function renderTrack(tr) {
  state.track = tr;
  const L = tr.ultimas || [], ico = (x) => (x.r > 0 ? "✓" : "✗");
  const sg = L.slice(0, state.expert ? 15 : 5).map((x) => `<div class="sg"><span>${hhmm(x.desde_ms)} ${x.dir > 0 ? "LONG" : "SHORT"} @ $${fmt(x.entry, 0)}</span>` +
    (x.status === "cerrada" ? `<b class="${x.r > 0 ? "ok" : "no"}">${ico(x)} ${x.result === "expiro" ? "expiró " : ""}${x.r >= 0 ? "+" : ""}${fmt(x.r, 1)} R</b>` : `<span class="muted">abierta</span>`) + `</div>`).join("");
  const c = tr.conteos || {};
  const sum = tr.muestra_suficiente ? `n=${tr.n}: ${tr.pct_tp}% llegó a objetivo · R esperado ${tr.exp_r >= 0 ? "+" : ""}${fmt(tr.exp_r, 2)}`
    : `Muestra insuficiente (n=${tr.n} de ${tr.min_n} mínimos): aún no se calcula % de acierto.`;
  $("sigList").innerHTML = (sg || '<div class="empty">Aún no hay señales registradas.</div>') +
    `<div class="sgsum">${sum}<br>Cerradas: ${(c.tp1 || 0) + (c.tp2 || 0)} objetivo · ${c.stop || 0} stop · ${c.expiro || 0} expiró · ${tr.abiertas} abiertas</div>`;
  $("sigSum").textContent = `Historial de señales (n=${tr.n})`;
  refreshDecMarkers();
}
async function loadTrack() { try { renderTrack(await (await fetch("/api/track-record")).json()); } catch (e) { /* reintenta */ } }
function refreshDecMarkers() {
  if (!markersApi || !state.lastBar) return;
  const tf = TF_MS[state.tf], out = [];
  for (const x of (state.track && state.track.ultimas) || []) {
    out.push({ time: ct(x.desde_ms - (x.desde_ms % tf)), position: x.dir > 0 ? "belowBar" : "aboveBar", color: x.dir > 0 ? C.up : C.down,
      shape: x.dir > 0 ? "arrowUp" : "arrowDown", text: `${x.dir > 0 ? "L" : "S"} ${fmt(x.entry, 0)}` });
    if (x.status === "cerrada" && x.result_t) out.push({ time: ct(x.result_t - (x.result_t % tf)), position: x.dir > 0 ? "aboveBar" : "belowBar",
      color: x.r > 0 ? C.up : C.down, shape: x.dir > 0 ? "arrowDown" : "arrowUp", text: `${x.r > 0 ? "✓" : "✗"} ${x.r >= 0 ? "+" : ""}${fmt(x.r, 1)}R` });
  }
  state.decMk = out; refreshMarkers();
}
const renderAdvice = (a) => renderHero({ advice: a, direccion: state.snap && state.snap.direccion });

/* ---------------- tamaño recomendado automático (backend: snapshot.decision.setup.usdt; sin él la sección queda oculta, sin sondear /api/auto-size para no ensuciar la consola con 404) ---------------- */
const calc = { margin: 100, lev: 5, side: "long" };   // solo para dibujar la caja de "Mi operación" (position.js); se rellena con el tamaño automático
function renderAutoSize(u) {
  const el = $("autoSize");
  if (!u || !(u.margen_usdt > 0)) { el.hidden = true; return; }
  calc.margin = u.margen_usdt; if (u.apalancamiento > 0) calc.lev = u.apalancamiento;
  el.hidden = false;
  el.innerHTML = `<div class="as-h"><b>Tamaño recomendado</b> <span class="muted">${u.sin_cuenta ? "" : "con tu saldo real"}</span></div>
    <div class="as-g"><span>Margen <b class="amt">${fmt(u.margen_usdt, u.margen_usdt < 100 ? 2 : 0)} USDT</b></span><span>Apalanc. <b>×${fmt(u.apalancamiento, 0)}</b></span><span>Tamaño <b class="amt">${u.qty_btc} BTC</b></span>
      <span>Pierdes <b class="r amt">${$m(-Math.abs(u.perdida_usdt))}</b></span><span>Ganas <b class="g amt">${$m(Math.abs(u.ganancia_usdt), 2, true)}</b></span></div>
    ${u.sin_cuenta ? `<div class="muted small">por cada 100 USDT de saldo · conecta tu Binance para usar tu saldo real</div>` : ""}`;
  if (typeof PosTool !== "undefined") PosTool.prim.update();
}

/* ---------------- tu cuenta de Binance ---------------- */
const eyePaint = () => { $("eyeBtn").textContent = document.body.classList.contains("hideamt") ? "Mostrar montos" : "Ocultar montos"; };
$("eyeBtn").onclick = () => { document.body.classList.toggle("hideamt"); localStorage.setItem("hideamt", document.body.classList.contains("hideamt") ? "1" : "0"); eyePaint(); };
if (localStorage.getItem("hideamt") === "1") document.body.classList.add("hideamt");
eyePaint();
const INCOME = { REALIZED_PNL: "Ganancia/pérdida realizada", FUNDING_FEE: "Funding", COMMISSION: "Comisión", TRANSFER: "Transferencia", INSURANCE_CLEAR: "Liquidación (seguro)" };
function posCells(me, a, g) {   // stop / objetivo / liquidación de mi operación con % desde el precio y $ de ganancia o pérdida
  const px = me.mark || state.lastPrice || me.entry, q = Math.abs(me.amt), sd = me.amt > 0 ? 1 : -1, oo = a.open_orders || [];
  const st = oo.find((o) => /STOP/.test(o.type) && !/TAKE/.test(o.type)), tp = oo.find((o) => /TAKE_PROFIT/.test(o.type));
  const cell = (n, lvl, col, none) => {
    if (!(lvl > 0)) return `<span>${n}<b class="muted">${none || "no puesto"}</b></span>`;
    const pc = tradePct(sd, px, lvl), d = (lvl - me.entry) * sd * q;   // % en el sentido de la operación: stop = pérdida, objetivo = ganancia
    return `<span>${n}<b style="color:${col}">${fmt(lvl, 0)}</b><i>${pctS(pc)} · <span class="amt">${$m(d, 2, true)}</span></i></span>`;
  };
  return cell(st ? "Tu stop" : "Stop sugerido", st ? st.stopPrice : g.suggested_stop, C.down) + cell("Objetivo", tp ? tp.stopPrice : 0, C.up, "no puesto") + cell("Te liquidan en", me.liq, C.warn, "—");
}
function renderAccount(a) {
  const body = $("acctBody");
  const pb = $("heroPos");
  const hp = (v) => { if (!!state.hasPos !== v) { state.hasPos = v; if (plan.data) planRender(); } };
  if (!a || !a.configured) {
    body.innerHTML = `<div class="empty">No conectada. Conéctala para ver tu saldo, tu operación y tus movimientos en tiempo real, y para que el asistente vigile tu stop.</div>
      <button class="btn primary" onclick="document.getElementById('connect').hidden=false">Cómo conectar (solo lectura)</button>`;
    $("acctSum").textContent = "Mi cuenta (sin conectar)";
    pb.hidden = true; hp(false); return;
  }
  if (a.status !== "ok") {
    body.innerHTML = `<div class="msg ${a.status === "rechazada" ? "peligro" : "info"}">${a.status === "rechazada" ? "⛔ Clave rechazada: " : a.status === "error" ? "Error: " : "Verificando permisos de la clave…"}${esc(a.msg || "")}</div>`;
    $("acctSum").textContent = "Mi cuenta";
    pb.hidden = true; hp(false); return;
  }
  const pos = (a.positions || []);
  const me = pos.find((p) => p.symbol === (state.snap?.symbol || "BTCUSDT"));
  const mv = [...(a.trades || []).map((t) => ({ t: t.t, txt: `${t.side === "BUY" ? "Compra" : "Venta"} ${t.qty} BTC a ${fmt(t.price, 1)}`, v: t.pnl - (t.fee_asset === "USDT" ? t.fee : 0) })),
    ...(a.income || []).filter((x) => x.type !== "COMMISSION" && x.type !== "REALIZED_PNL").map((x) => ({ t: x.t, txt: INCOME[x.type] || x.type, v: x.amount }))]
    .sort((x, y) => y.t - x.t).slice(0, 15);
  const ord = (a.open_orders || []).map((o) => `<div class="li"><span class="t">${esc(({STOP_MARKET: "Stop", STOP: "Stop", TRAILING_STOP_MARKET: "Stop móvil", TAKE_PROFIT_MARKET: "Objetivo", TAKE_PROFIT: "Objetivo", LIMIT: "Límite", MARKET: "Mercado"})[o.type] || o.type)}</span><span>${o.side === "BUY" ? "Compra" : "Venta"} ${o.qty || ""} ${o.stopPrice ? "· activa en " + fmt(o.stopPrice, 0) : o.price ? "· a " + fmt(o.price, 0) : ""}</span><span></span></div>`).join("");
  $("acctSum").innerHTML = `Mi cuenta (saldo <span class="amt">$${fmt(a.wallet, 0)}</span>)`;
  // lo de la operación abierta (posición, PnL, stop, objetivo) vive solo en la tarjeta "Mi operación": aquí no se repite
  body.innerHTML = `${a.demo ? '<div class="msg riesgo">CUENTA DEMO sintética (modo simulador)</div>' : ""}
    ${a.ip_restricted === false ? '<div class="msg riesgo">Tu clave no está restringida a tu IP. Es recomendable restringirla en Binance.</div>' : ""}
    <div class="kp"><div class="vbox"><h4>Saldo</h4><div class="v amt">$${fmt(a.wallet, 2)}</div></div>
      <div class="vbox"><h4>Disponible</h4><div class="v amt">$${fmt(a.available, 2)}</div></div>
      ${me ? "" : `<div class="vbox"><h4>Ganancia abierta</h4><div class="v amt" style="color:${a.unrealized >= 0 ? C.up : C.down}">${$m(a.unrealized, 2, true)}</div></div>`}</div>
    ${me ? "" : `${pos.length ? "" : '<div class="empty">Sin operación abierta.</div>'}<div class="card-h sub"><h3>Órdenes abiertas</h3></div>${ord || '<div class="empty">Ninguna.</div>'}`}
    <div class="card-h sub"><h3>Movimientos recientes</h3></div>
    <div class="list">${mv.map((m) => `<div class="li"><span class="t">${hhmmss(m.t)}</span><span>${esc(m.txt)}</span><b class="amt" style="color:${m.v >= 0 ? C.up : C.down}">${$m(m.v, 2, true)}</b></div>`).join("") || '<div class="empty">Sin movimientos.</div>'}</div>
    <div class="muted small">Actualizado ${hhmmss(a.updated_ms)}</div>`;
  // tarjeta "Mi operación"
  hp(!!me);
  if (me && a.guidance) {
    const g = a.guidance, riskUsd = (a.wallet || 0) * (+$("pRisk").value || 1) / 100, lossUsd = Math.max(0, -me.pnl);
    const msgs = g.messages.map(([k, m]) => {
      if (/^Tienes stop/.test(m)) return `<div class="okline">✓ ${esc(m.replace(/\.?\s*Bien\.?$/, ""))}</div>`;
      if (/^Las señales siguen a favor/.test(m)) return `<div class="okline">✓ El mercado sigue a tu favor</div>`;
      if (/^(Las señales se voltearon EN CONTRA|El mercado ya no te favorece)/.test(m)) return !g.has_stop || lossUsd > riskUsd ? `<div class="msg riesgo">El mercado ya no te favorece. Revisa tu stop.</div>` : "";
      if (/^Señales mixtas/.test(m)) return "";
      return `<div class="msg ${k}">${esc(m)}</div>`;
    }).join("");
    pb.hidden = false;
    pb.innerHTML = `<div class="ph"><span>MI OPERACIÓN: <span style="color:${me.amt > 0 ? C.up : C.down}">${me.amt > 0 ? "LONG" : "SHORT"}</span> ×${me.leverage || "?"}</span>
      <span class="pnlv amt" style="color:${me.pnl >= 0 ? C.up : C.down}">${$m(me.pnl, 2, true)} <small>(${pctS(me.margin > 0 ? me.pnl / me.margin * 100 : 0, 1)})</small></span></div>
      <div class="pg"><span>Entrada<b>${fmt(me.entry, 0)}</b></span>${posCells(me, a, g)}</div>${msgs}`;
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
  try { const p = await (await fetch("/api/prefs")).json(); $("pStyle").value = p.estilo; $("pFreq").value = p.frecuencia; if (p.riesgo_pct != null) $("pRisk").value = String(+p.riesgo_pct); } catch (e) { /* opcional */ }
}
async function savePrefs() {
  try {
    await fetch("/api/prefs", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ estilo: $("pStyle").value, frecuencia: $("pFreq").value }) });
  } catch (e) { return; }
  setTimeout(() => { loadAdvisor(); }, 1200);   // el motor recalcula cada 1 s
}
async function saveRisk() {
  try { await fetch("/api/prefs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ riesgo_pct: +$("pRisk").value }) }); } catch (e) { return; }
}
$("pRisk").addEventListener("change", saveRisk);
$("pStyle").addEventListener("change", savePrefs); $("pFreq").addEventListener("change", savePrefs);

async function loadAdvisor() {
  try {
    const r = await (await fetch("/api/advisor?limit=30")).json(), h = r.history;
    const wr = h.n ? Math.round(h.wins / h.n * 100) : 0;
    $("advStats").innerHTML = `<div class="vbox"><h4>Recomendaciones</h4><div class="v">${h.n}</div></div>
      <div class="vbox"><h4>Ganadoras</h4><div class="v">${h.n ? wr + "%" : "—"}</div></div>
      <div class="vbox"><h4>Resultado total</h4><div class="v" style="color:${h.net_pct >= 0 ? C.up : C.down}">${h.n ? pctS(h.net_pct) : "—"}</div></div>`;
    $("advList").innerHTML = h.items.map((x) => {
      const res = x.result_pct == null ? '<span class="muted">abierta</span>' : `<b style="color:${x.result_pct >= 0 ? C.up : C.down}">${x.result_pct >= 0 ? "Ganó" : "Perdió"} ${pctS(x.result_pct)}</b>`;
      return `<div class="li adv-li"><span class="t">${new Date(x.open_t).toLocaleDateString("es-MX", { day: "2-digit", month: "short" })}<br>${hhmmss(x.open_t)}</span>
        <span><span class="tag ${x.side > 0 ? "up" : "down"}">${x.side > 0 ? "LONG" : "SHORT"}</span> ${fmt(x.entry, 0)} → ${x.exit ? fmt(x.exit, 0) : "…"} ${state.expert ? `<small class="muted">${esc(x.why || "")}</small>` : ""}</span>${res}</div>`;
    }).join("") || `<div class="empty">Aún no hay recomendaciones cerradas. Cada vez que el asistente diga COMPRAR o VENDER, aquí verás si ganó o perdió.</div>`;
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
  loadChart(state.tf, { keep: true }); loadAlerts(); loadAdvisor(); loadPrefs(); load24h();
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
  bus.emit("mode", on); refreshMarkers();
  showTab("assist");
  applyLy();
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
  const tf0 = localStorage.getItem("tf"); const tfs0 = TF_MS[tf0] ? tf0 : "1m"; tfPaint(tfs0); await loadChart(tfs0); setExpert(state.expert); load24h(); loadAlerts(); loadAdvisor(); loadPrefs();
  if (pred.on) predict(true).then(() => { if (!pred.data) predClear(); });
  setInterval(loadAlerts, 30000); loadTrack(); setInterval(loadTrack, 60000); setInterval(load24h, 300000); setInterval(loadAdvisor, 15000);
})();

// Versión instalada (para saber si tienes lo último)
fetch("/api/health").then((r) => r.json()).then((h) => { const el = document.getElementById("appVer"); if (el && h.version) el.textContent = "· versión " + h.version; }).catch(() => {});
