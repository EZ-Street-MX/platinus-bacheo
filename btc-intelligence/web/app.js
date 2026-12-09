/* BTC Intelligence — cliente. Sin frameworks: WebSocket + Lightweight Charts (Apache-2.0) + canvas. */
"use strict";
const $ = (id) => document.getElementById(id);
const LC = window.LightweightCharts;
const TF_MS = { "5s": 5e3, "15s": 15e3, "1m": 6e4, "5m": 3e5, "15m": 9e5, "1h": 36e5 };
const TZ = -new Date().getTimezoneOffset() * 60; // las gráficas muestran hora local
const C = { up: "#16c784", down: "#f0465a", warn: "#f5b80b", muted: "#8a93a3", line: "#262c36" };
const state = { tf: "5m", advice: null, expert: localStorage.getItem("expert") === "1", lastBar: null, cvdBase: 0, ema9: null, ema21: null, vw: { day: null, pv: 0, vv: 0 },
  priceLines: [], markers: [], heat: [], lastPrice: null, snap: null, open24: null, alertsSeen: new Set() };

const fmt = (x, d = 1) => (x == null || isNaN(x)) ? "—" : Number(x).toLocaleString("es-MX", { minimumFractionDigits: d, maximumFractionDigits: d });
const usd = (x) => x == null ? "—" : x >= 1e9 ? `$${(x / 1e9).toFixed(2)} B` : x >= 1e6 ? `$${(x / 1e6).toFixed(2)} M` : x >= 1e3 ? `$${(x / 1e3).toFixed(0)} K` : `$${x.toFixed(0)}`;
const hhmmss = (t) => new Date(t).toLocaleTimeString("es-MX", { hour12: false });
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const ct = (tms) => Math.floor(tms / 1000) + TZ;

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
    cvdS = chart.addSeries(LC.LineSeries, { color: "#5ad8e6", lineWidth: 2, priceLineVisible: false, title: "CVD" }, 1);
    cvdS.setData(state.cvdData || []);
    try { chart.panes()[1].setHeight(120); } catch (e) { /* */ }
  } else if (!on && cvdS) { chart.removeSeries(cvdS); cvdS = null; }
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
  state.cvdData = cvd;
  candles.setData(cd); volume.setData(vd); if (cvdS) cvdS.setData(cvd); ema9S.setData(e9); ema21S.setData(e21); vwapS.setData(vw);
  updateLiveIndicators(state.lastBar);
  refreshMarkers();
  if (opts.keep && !atRT && vis) { try { ts.setVisibleRange(vis); } catch (e) { /* */ } }
  else ts.scrollToRealTime();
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
  try { candles.update(candle(b)); volume.update(volBar(b)); updateLiveIndicators(b); } catch (e) { loadChart(state.tf, { keep: true }); }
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
const off = document.createElement("canvas"), octx = off.getContext("2d");

function drawHeat() {
  const cols = state.heat; if (!cols.length) return;
  const last = cols[cols.length - 1], nb = last.bids.length, step = last.step;
  const dpr = window.devicePixelRatio || 1, W = heatCanvas.clientWidth, H = heatCanvas.clientHeight;
  if (heatCanvas.width !== Math.round(W * dpr) || heatCanvas.height !== Math.round(H * dpr)) { heatCanvas.width = Math.round(W * dpr); heatCanvas.height = Math.round(H * dpr); }
  const axisW = 64, plotW = W - axisW;
  const curLo = last.lo;
  // escala de color: percentil 97 de valores no nulos recientes (robusto a muros enormes)
  const sample = [];
  for (let k = Math.max(0, cols.length - 60); k < cols.length; k++) for (let i = 0; i < nb; i++) { const v = cols[k].bids[i] + cols[k].asks[i]; if (v > 0) sample.push(v); }
  sample.sort((a, b) => a - b);
  const ref = sample.length ? sample[Math.floor(sample.length * 0.97)] : 1, lref = Math.log1p(ref);
  off.width = HEAT_COLS; off.height = nb;
  const img = octx.createImageData(HEAT_COLS, nb), d = img.data;
  const x0 = HEAT_COLS - cols.length;
  for (let k = 0; k < cols.length; k++) {
    const col = cols[k], shift = Math.round((col.lo - curLo) / step);
    for (let i = 0; i < nb; i++) {
      const row = i + shift; if (row < 0 || row >= nb) continue;
      const v = col.bids[i] + col.asks[i];
      const c = Math.min(255, Math.floor(255 * Math.log1p(v) / lref * 0.85));
      const y = nb - 1 - row, p = (y * HEAT_COLS + x0 + k) * 4;
      d[p] = LUT[c * 3]; d[p + 1] = LUT[c * 3 + 1]; d[p + 2] = LUT[c * 3 + 2]; d[p + 3] = 255;
    }
  }
  octx.putImageData(img, 0, 0);
  hctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  hctx.fillStyle = "#06080b"; hctx.fillRect(0, 0, W, H);
  hctx.imageSmoothingEnabled = false;
  hctx.drawImage(off, 0, 0, HEAT_COLS, nb, 0, 0, plotW, H);
  const yOf = (p) => H - ((p - curLo) / step) * (H / nb);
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
  hctx.fillStyle = "#0e1116"; hctx.fillRect(plotW, 0, axisW, H);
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
  const order = ["30s", "1m", "5m", "15m", "1h"];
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
  if (!bk.synced || !bk.bids.length) { $("book").innerHTML = `<div class="empty">Sincronizando libro…</div>`; return; }
  const asks = bk.asks.slice(0, 14).reverse(), bids = bk.bids.slice(0, 14);
  const mx = Math.max(...asks.map((x) => x[1]), ...bids.map((x) => x[1]));
  const wp = new Set(walls.map((w) => w.price));
  const row = (x, side) => `<div class="row ${side}${wp.has(x[0]) ? " wall" : ""}"><span class="p">${fmt(x[0], 1)}</span><span>${fmt(x[1], 3)}</span><span>${usd(x[0] * x[1])}</span><i class="fill" style="width:${(x[1] / mx * 100).toFixed(1)}%"></i></div>`;
  const spread = bk.asks[0][0] - bk.bids[0][0];
  $("book").innerHTML = `<div class="row muted"><span>Precio</span><span>Cantidad</span><span>USD</span></div>` + asks.map((x) => row(x, "ask")).join("") +
    `<div class="mid">${fmt((bk.asks[0][0] + bk.bids[0][0]) / 2, 1)} <small class="muted">spread ${fmt(spread, 1)}</small></div>` + bids.map((x) => row(x, "bid")).join("");
  const imb = (v) => v == null ? "—" : `<span style="color:${v > 0 ? C.up : C.down}">${v > 0 ? "+" : ""}${(v * 100).toFixed(0)}%</span>`;
  $("imb").innerHTML = `Desequilibrio ±0.1%: ${imb(bk.imb_01)} · ±0.5%: ${imb(bk.imb_05)}`;
  $("walls").innerHTML = walls.length ? "Muros: " + walls.sort((a, b) => b.usd - a.usd).slice(0, 6).map((w) => `<span class="tag ${w.side === "bid" ? "up" : "down"}">${w.side === "bid" ? "compra" : "venta"} ${fmt(w.price, 0)} · ${usd(w.usd)} · ${w.age_s}s</span>`).join(" ") : "Sin muros anormales cerca del precio.";
}

function renderLists(s) {
  $("bigThr").textContent = `umbral dinámico ≥ ${usd(s.big_threshold_usd)} (barridos agrupados)`;
  $("big").innerHTML = s.big_trades.slice().reverse().map((b) => `<div class="li ${b.sell ? "sell" : "buy"}"><span class="t">${hhmmss(b.t)}</span>
    <span class="s">${b.sell ? "VENTA agresiva" : "COMPRA agresiva"} ${usd(b.usd)}${b.fills > 1 ? ` <small class="muted">(${b.fills} ejecuciones)</small>` : ""}</span><span class="num">${fmt(b.price, 1)}</span></div>`).join("") || `<div class="empty">Sin operaciones grandes recientes.</div>`;
  $("liqs").innerHTML = s.liquidations.slice().reverse().map((x) => `<div class="li ${x.side === "SELL" ? "sell" : "buy"}"><span class="t">${hhmmss(x.t)}</span>
    <span class="s">${x.side === "SELL" ? "Largo liquidado" : "Corto liquidado"} ${usd(x.usd)} <small class="muted">${esc(x.venue || "")}</small></span><span class="num">${fmt(x.price, 1)}</span></div>`).join("") || `<div class="empty">Sin liquidaciones recientes.</div>`;
  $("liqEvents").innerHTML = (s.liq_events || []).slice().reverse().map((e) => `<div class="li"><span class="t">${hhmmss(e.t)}</span>
    <span>${e.type === "aparece" ? "Aparece" : e.type === "consumido" ? "Consumido" : "Retirado"} muro de ${e.side === "bid" ? "compra" : "venta"} ${fmt(e.price, 0)} (${usd(e.usd)})${e.spoof_like ? ' <span class="tag neu">compatible con spoofing</span>' : ""}</span><span></span></div>`).join("") || `<div class="empty">Sin cambios relevantes de liquidez.</div>`;
  const p = s.paper;
  $("paper").innerHTML = !p || !p.n ? `<div class="empty">Sin operaciones simuladas cerradas todavía${p && p.open ? ` (${p.open} abiertas)` : ""}.</div>` :
    `<div class="pstats"><div class="vbox"><h4>Operaciones</h4><div class="v">${p.n}</div></div><div class="vbox"><h4>Acierto</h4><div class="v">${(p.win_rate * 100).toFixed(0)}%</div></div>
    <div class="vbox"><h4>Neto total</h4><div class="v" style="color:${p.total_bps >= 0 ? C.up : C.down}">${fmt(p.total_bps, 1)} bps</div></div>
    <div class="vbox"><h4>Promedio</h4><div class="v">${fmt(p.avg_bps, 2)} bps</div></div><div class="vbox"><h4>Drawdown máx.</h4><div class="v">${fmt(p.max_dd_bps, 1)} bps</div></div>
    <div class="vbox"><h4>Abiertas</h4><div class="v">${p.open}</div></div></div>`;
}

function renderHeader(s) {
  const pe = $("price");
  if (state.lastPrice != null && s.price !== state.lastPrice) { pe.classList.toggle("up", s.price > state.lastPrice); pe.classList.toggle("down", s.price < state.lastPrice); }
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

function setPrice(p) {
  $("price").textContent = fmt(p, 1);
  if (state.open24) { const c = (p / state.open24 - 1) * 100; $("chg").textContent = `${c >= 0 ? "+" : ""}${c.toFixed(2)}% 24h`; $("chg").style.color = c >= 0 ? C.up : C.down; }
  document.title = `${fmt(p, 0)} · BTC Intelligence`;
  state.lastPrice = p;
}

function onSnapshot(s) {
  state.snap = s;
  renderHeader(s);
  if (s.price === s.price && s.price != null) setPrice(s.price);
  if (s.advice) renderAdvice(s.advice);
  renderAccount(s.account);
  if (s.signals && Object.keys(s.signals).length) {
    renderSignals(s.signals);
    if (state.expert) setLevels(s.signals["15m"]);
  }
  renderPressure(s.pressure); renderVol(s.volatility || {}); renderExtras(s.extras); renderBook(s.book, s.walls || []); renderLists(s);
  if (s.heat) { state.heat.push({ ...s.heat, t: s.t, price: s.price }); if (state.heat.length > HEAT_COLS) state.heat.shift(); drawHeat(); }
}

/* ---------------- asistente ---------------- */
const ACT = { LONG: ["long", "COMPRAR", "long · ganas si sube"], SHORT: ["short", "VENDER", "short · ganas si baja"],
  ESPERAR: ["wait", "ESPERAR", "no hagas nada por ahora"], VIGILAR: ["watch", "ATENTO", "aún no entres"], SALIR: ["exit", "CERRAR", "sal de la operación"] };
const pct = (a, b) => `${((a / b - 1) * 100).toFixed(2)}%`;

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
  $("heroPlan").hidden = !show;
  if (show) {
    const sideTxt = p.side > 0 ? "baja" : "sube";
    $("heroPlan").innerHTML = `<div class="tile"><label>${a.state === "activa" ? "Entraste en" : "Entrar en"}</label><b>${fmt(p.entry, 0)}</b></div>
      <div class="tile stop"><label>Salir si ${sideTxt} a (stop)</label><b>${fmt(p.stop, 0)}</b><small>${pct(p.stop, p.entry)}</small></div>
      <div class="tile tp"><label>Objetivo 1 (asegura)</label><b>${fmt(p.tp1, 0)}</b><small>${pct(p.tp1, p.entry)}</small></div>
      <div class="tile tp"><label>Objetivo 2 (final)</label><b>${fmt(p.tp2, 0)}</b><small>${pct(p.tp2, p.entry)}</small></div>`;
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
  const NAME = { "1m": "1 min", "5m": "5 min", "15m": "15 min", "1h": "1 hora" };
  $("hzChips").innerHTML = Object.entries(a.horizons || {}).map(([h, x]) => {
    const c = x.bias === "alcista" ? "up" : x.bias === "bajista" ? "down" : "flat", ar = c === "up" ? "▲" : c === "down" ? "▼" : "■";
    return `<div class="hzc ${c}" title="${x.bias} ${x.intensity}/100"><b>${ar}</b>${NAME[h] || h}</div>`;
  }).join("");
  if (!prev || prev.action !== a.action || JSON.stringify(prev.plan) !== JSON.stringify(a.plan)) setLevels(state.snap?.signals?.["15m"]);
}

/* ---------------- calculadora: monto + apalancamiento ---------------- */
const calc = { margin: +(localStorage.getItem("cMargin") || 100), lev: +(localStorage.getItem("cLev") || 5), side: localStorage.getItem("cSide") || "auto", t: null };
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
  document.querySelectorAll("#cSide button").forEach((b) => b.classList.toggle("on", b === e.target)); calcChanged();
});
async function runCalc() {
  let r;
  try { r = await (await fetch(`/api/plan?margin=${calc.margin}&leverage=${calc.lev}&side=${calc.side}`)).json(); } catch (e) { return; }
  const out = $("cOut");
  if (!r.ok) { out.innerHTML = `<div class="empty">${esc(r.msg || "Sin datos")}</div>`; return; }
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
  const ord = (a.open_orders || []).map((o) => `<div class="li"><span class="t">${esc(o.type)}</span><span>${o.side === "BUY" ? "Compra" : "Venta"} ${o.qty || ""} ${o.stopPrice ? "· activa en " + fmt(o.stopPrice, 0) : o.price ? "· a " + fmt(o.price, 0) : ""}</span><span></span></div>`).join("");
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
  $("alerts").innerHTML = list.map((a) => {
    const tag = a.dir > 0 ? "up" : a.dir < 0 ? "down" : "neu";
    let out = "";
    if (a.outcome && a.outcome.ret_bps) {
      out = Object.entries(a.outcome.ret_bps).map(([h, v]) => `<span style="color:${v * (a.dir || 1) >= 0 ? C.up : C.down}">${h}: ${v > 0 ? "+" : ""}${v} bps</span>`).join(" · ");
    } else out = '<span class="muted">midiendo resultado posterior…</span>';
    return `<div class="li"><span class="t">${hhmmss(a.t)}<br>${fmt(a.price, 0)}</span><div><div class="al-title"><span class="tag ${tag}">${esc(a.type)}</span>${esc(a.title)}</div>
      <div class="al-text">${esc(a.text)}</div><div class="al-out">${out}</div></div></div>`;
  }).join("") || `<div class="empty">Sin alertas todavía.</div>`;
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
    let m; try { m = JSON.parse(ev.data); } catch (e) { return; }
    if (m.type === "live") { pend.live = m; schedule(); }
    else if (m.type === "book") { pend.book = m.book; schedule(); }
    else if (m.type === "snapshot") { pend.snap = m.data; schedule(); }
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
  loadChart(state.tf, { keep: true }); loadAlerts(); loadAdvisor(); load24h(); runCalc();
}
function wake() { backoff = 1000; connect(); resync(true); }   // Safari mata el WebSocket en segundo plano
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") wake(); });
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
  ensureCvd(on); refreshMarkers();
  showTab("assist");
  setLevels(state.snap?.signals?.["15m"]);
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
  await loadChart("5m"); setExpert(state.expert); load24h(); loadAlerts(); loadAdvisor(); setTimeout(runCalc, 1500);
  setInterval(loadAlerts, 30000); setInterval(load24h, 300000); setInterval(loadAdvisor, 15000);
})();
