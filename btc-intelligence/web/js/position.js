/* BTC Intelligence — herramienta de posición Long/Short (caja entrada / TP / SL arrastrable con ratón o dedo).
   Usa el tamaño automático (calc: margen y apalancamiento recomendados) y la fórmula de liquidación de btcintel/risk.py (mmr 0,4 %). */
"use strict";
const PosTool = (() => {
  const KEY = "posTool", MMR = 0.004, FEE = 0.0004;   // comisión taker estimada por lado (4 pb, igual que el motor)
  let P = null, active = false, drag = null, SB = [], SBS = { pred: [], plan: [] };   // SB: cajas de Predecir ("pred") + "Analizar ahora" ("plan"); no se guardan
  /* un solo setup dibujado: el plan de Analizar si existe; si no, el escenario principal de Predecir */
  const shown = () => {
    const pl = SBS.plan.filter((b) => LY.get("analisis"));
    if (pl.length) { const o = (b) => (b.est === "abierto" ? 0 : b.dash ? 2 : 1); return [pl.slice().sort((a, c) => o(a) - o(c))[0]]; }
    const pr = SBS.pred.filter((b) => LY.get("pred")); if (!pr.length) return [];
    return [pr.find((b) => b.id === "principal") || pr.find((b) => !b.cond) || pr[0]];
  };
  const layerOf = (b) => (b.src === "plan" ? "analisis" : "pred");
  try { P = JSON.parse(localStorage.getItem(KEY) || "null"); } catch (e) { P = null; }
  if (!P || !(P.entry > 0)) P = null;
  const save = () => localStorage.setItem(KEY, JSON.stringify(P));
  const host = () => $("chart");

  function metrics() {
    if (!P) return null;
    const { side, entry, tp, sl } = P, margin = calc.margin, lev = calc.lev, notional = margin * lev, qty = notional / entry, fee = notional * FEE * 2;
    const gain = qty * (tp - entry) * side - fee, loss = qty * (entry - sl) * side + fee;
    const liq = side > 0 ? entry * (1 - 1 / lev) / (1 - MMR) : entry * (1 + 1 / lev) / (1 + MMR);
    const risk = Math.abs(entry - sl), rr = risk > 0 ? Math.abs(tp - entry) / risk : null;
    return { margin, lev, notional, qty, gain, loss, liq, rr, tpPct: (tp / entry - 1) * 100, slPct: (sl / entry - 1) * 100, liqPct: (liq / entry - 1) * 100,
      liqBeforeSl: side > 0 ? liq > sl : liq < sl };
  }

  /* ---- setup de Predecir: cajas finitas (verde = objetivos, roja = stop), zonas grises y etiquetas ---- */
  const HRS = 36, nf = (v, d = 0) => fmt(v, d);
  const barSec = () => (typeof TF_MS !== "undefined" && TF_MS[state.tf] ? TF_MS[state.tf] / 1000 : 3600);
  function xRange(b, width) {
    const ts = chart.timeScale(), i0 = idxOfSec(b.t), xs = i0 < 0 ? 0 : ts.logicalToCoordinate(i0);
    const xe = ts.logicalToCoordinate((i0 < 0 ? 0 : i0) + Math.round(HRS * 3600 / barSec()));
    return { x0: Math.max(-2, xs == null ? 0 : xs), x1: Math.min(width, xe == null ? width : xe) };
  }
  const money = (b) => { const q = b.qty > 0 ? b.qty : calc.margin * calc.lev / b.entry; return { q, g1: q * (b.tp - b.entry) * b.side, g2: b.tp2 ? q * (b.tp2 - b.entry) * b.side : null, loss: q * (b.entry - b.sl) * b.side }; };
  function drawZone(ctx, z, width) {
    const y = (p) => candles.priceToCoordinate(p), yA = y(z.zona.lo), yB = y(z.zona.hi); if (yA == null || yB == null) return;
    const ts = chart.timeScale(), i0 = idxOfSec(ct(z.zona.t)), xs = i0 < 0 ? 0 : ts.logicalToCoordinate(i0), r = xRange(z, width), xa = Math.max(0, xs == null ? 0 : xs);
    const yy = Math.min(yA, yB), hh = Math.max(2, Math.abs(yA - yB)), ww = Math.max(0, r.x1 - xa);
    ctx.fillStyle = "rgba(150,160,178,.06)"; ctx.fillRect(xa, yy, ww, hh);
    ctx.strokeStyle = "rgba(150,160,178,.55)"; ctx.lineWidth = 1; ctx.strokeRect(xa, yy, ww, hh);
  }
  function labelsOf(b, narrow) {
    const m = money(b), pc = (p) => pctS(tradePct(b.side, b.entry, p)), r = b.rs || {};   // stop = pérdida (−), objetivo = ganancia (+), también en SHORT
    const usd = (v) => $m(v, 0, true);
    const risk = Math.abs(b.entry - b.sl), rr = risk > 0 ? Math.abs(b.tp - b.entry) / risk : null, rr2 = b.tp2 && risk > 0 ? Math.abs(b.tp2 - b.entry) / risk : null;
    const head0 = b.head || "Entrar", head = head0.includes("→") ? head0 : `${head0} ${nf(b.entry)}`, L = [];
    const full = typeof LY === "undefined" || LY.get("objLbl");     // apagado: etiquetas de ganancia mínimas y discretas
    if (!full) {
      if (b.tp2) L.push({ k: "tp2", g: 1, soft: 1, t: `G2 ${nf(b.tp2)}` });
      L.push({ k: "tp", g: 1, soft: 1, t: `G${b.tp2 ? "1" : ""} ${nf(b.tp)}` });
    } else {
    if (b.tp2) L.push({ k: "tp2", g: 1, t: narrow ? `Ganancia 2 ${nf(b.tp2)} ${pc(b.tp2)} ${usd(m.g2)}` : `Ganancia 2: ${nf(b.tp2)} (${pc(b.tp2)}) · ${usd(m.g2)}${r.tp2 ? " · " + r.tp2 : ""}` });
    L.push({ k: "tp", g: 1, t: narrow ? `Ganancia ${b.tp2 ? "1 " : ""}${nf(b.tp)} ${pc(b.tp)} ${usd(m.g1)}` : `Ganancia${b.tp2 ? " 1" : ""}: ${nf(b.tp)} (${pc(b.tp)}) · ${usd(m.g1)}${r.tp1 ? " · " + r.tp1 : ""}` });
    }
    L.push({ k: "entry", g: 0, t: narrow ? `Entrar ${nf(b.entry)}` : `${head} · ganas ${rr == null ? "—" : rr.toFixed(1)} por cada 1 que arriesgas · Cantidad ${m.q.toFixed(3)} BTC${b.tag ? " · " + b.tag : ""}` });
    L.push({ k: "sl", g: -1, t: narrow ? `Stop ${nf(b.sl)} ${usd(-m.loss)}` : `Salir si pierde: ${nf(b.sl)} (${pc(b.sl)}) · ${usd(-m.loss)}${r.stop ? " · " + r.stop : ""}` });
    return L;
  }
  function drawSetup(ctx, b, width) {
    const y = (p) => candles.priceToCoordinate(p), yE = y(b.entry), yT = y(b.tp), yS = y(b.sl), yT2 = b.tp2 ? y(b.tp2) : null;
    if (yE == null || yT == null || yS == null) return;
    let { x0, x1 } = xRange(b, width);
    const xl = state.times.length ? chart.timeScale().logicalToCoordinate(idxOfSec(state.times[state.times.length - 1])) : null;   // solo a la derecha de la última vela (no tapa velas)
    const big = b.src === "plan";   // plan de Analizar: caja ancha y marcada (el de Predecir queda discreto)
    if (big) { x0 = Math.min(xl == null ? width * 0.5 : xl + 8, width * 0.6); x1 = width; }
    else x0 = Math.max(x0, xl == null ? 0 : xl + 6, width - 150);
    x1 = width; if (x1 <= x0) return;
    if (big) {   // plan de Analizar: SIN cajas. 3 líneas claras (entrar / ganas aquí / stop) y una flecha en la última vela
      const ln = (yy, col, d, lw) => { ctx.save(); ctx.setLineDash(d); ctx.strokeStyle = col; ctx.lineWidth = lw; ctx.beginPath(); ctx.moveTo(0, yy); ctx.lineTo(width, yy); ctx.stroke(); ctx.restore(); };
      ln(yT, "rgba(22,199,132,.95)", [], 2); if (yT2 != null) ln(yT2, "rgba(22,199,132,.45)", [3, 4], 1); ln(yS, "rgba(240,70,90,.95)", [], 2); ln(yE, "rgba(232,235,240,.9)", [6, 4], 1.5);
      const up = b.tp > b.entry, xa = (xl == null ? width * 0.6 : xl) + 18, col = up ? "#16c784" : "#f0465a", s = 11;
      if (xa < width - 10) {
        ctx.save(); ctx.fillStyle = col; ctx.beginPath();
        if (up) { ctx.moveTo(xa, yE - 4 - 2 * s); ctx.lineTo(xa - s, yE - 4 - s); ctx.lineTo(xa + s, yE - 4 - s); }
        else { ctx.moveTo(xa, yE + 4 + 2 * s); ctx.lineTo(xa - s, yE + 4 + s); ctx.lineTo(xa + s, yE + 4 + s); }
        ctx.closePath(); ctx.fill(); ctx.restore();
      }
      return;
    }
    const w = x1 - x0, box = (ya, yb, col) => { ctx.fillStyle = col; ctx.fillRect(x0, Math.min(ya, yb), w, Math.abs(yb - ya)); };
    box(yE, yT, big ? "rgba(22,199,132,.26)" : "rgba(22,199,132,.045)"); box(yE, yS, big ? "rgba(240,70,90,.26)" : "rgba(240,70,90,.045)");
    const dash = b.dash ? [5, 4] : [];
    const edge = (ya, yb, col) => { ctx.save(); ctx.setLineDash(dash); ctx.strokeStyle = col; ctx.lineWidth = big ? 1.5 : 1; ctx.strokeRect(x0 + .5, Math.min(ya, yb), w - 1, Math.abs(yb - ya)); ctx.restore(); };
    edge(yE, yT, big ? "rgba(22,199,132,.7)" : "rgba(22,199,132,.3)"); edge(yE, yS, big ? "rgba(240,70,90,.7)" : "rgba(240,70,90,.3)");
    const line = (yy, col, d, lw) => { ctx.save(); ctx.setLineDash(d); ctx.strokeStyle = col; ctx.lineWidth = big ? (lw || 3) : 1; ctx.globalAlpha = big ? 1 : .4; ctx.beginPath(); ctx.moveTo(big ? x0 - 12 : x0, yy); ctx.lineTo(x1, yy); ctx.stroke(); ctx.restore(); };
    line(yT, "#16c784", []); if (yT2 != null) line(yT2, "#16c784", [3, 3], 1.5); line(yS, "#f0465a", []); line(yE, "#e8ebf0", [6, 3]);
  }

  class PosPrim extends Prim {
    constructor() { super("top"); }
    draw(ctx, { width, height }) {
      const vis = shown();
      for (const z of vis) if (z.zona) drawZone(ctx, z, width);
      for (const b of vis) drawSetup(ctx, b, width);
      if (!P || !active) return;
      const ts = chart.timeScale(), y = (p) => candles.priceToCoordinate(p);
      const yE = y(P.entry), yT = y(P.tp), yS = y(P.sl); if (yE == null || yT == null || yS == null) return;
      const i0 = idxOfSec(P.t), xs0 = i0 < 0 ? 0 : ts.logicalToCoordinate(i0), x0 = Math.max(-2, xs0 == null ? 0 : xs0);
      if (x0 > width) return;
      const m = metrics(), up = P.side > 0;
      ctx.fillStyle = "rgba(22,199,132,.16)"; ctx.fillRect(x0, Math.min(yE, yT), width - x0, Math.abs(yT - yE));
      ctx.fillStyle = "rgba(240,70,90,.16)"; ctx.fillRect(x0, Math.min(yE, yS), width - x0, Math.abs(yS - yE));
      const line = (yy, col, w, dash) => { ctx.save(); ctx.setLineDash(dash || []); ctx.strokeStyle = col; ctx.lineWidth = w; ctx.beginPath(); ctx.moveTo(x0, yy); ctx.lineTo(width, yy); ctx.stroke(); ctx.restore(); };
      line(yT, "#16c784", 1.5); line(yS, "#f0465a", 1.5); line(yE, "#e8ebf0", 1.5, [6, 3]);
      // liquidación aproximada (solo si cae dentro de la vista)
      const yL = y(m.liq); if (yL != null && yL > 0 && yL < height) { line(yL, "#ff8c1a", 1, [2, 3]); pill(ctx, x0 + 6, yL, `Liq ${fmt(m.liq, 0)}`, "rgba(255,140,26,.9)", "#111"); }
      // etiquetas (a la izquierda de la caja, siempre visibles aunque la caja empiece fuera de la vista)
      const lx = Math.min(Math.max(x0, 0) + 6, Math.max(6, width - 250));
      const sg = (v) => $m(v, 2, true);
      pill(ctx, lx, yT + (up ? 13 : -13), `Obj ${pctS(tradePct(P.side, P.entry, P.tp))} · ${sg(m.gain)}`, "rgba(22,199,132,.95)", "#06140d");
      pill(ctx, lx, yS + (up ? -13 : 13), `Stop ${pctS(tradePct(P.side, P.entry, P.sl))} · ${sg(-m.loss)}`, "rgba(240,70,90,.95)", "#fff");
      pill(ctx, lx, yE - 0, `${up ? "LONG" : "SHORT"} ×${m.lev} · ganas ${m.rr == null ? "—" : m.rr.toFixed(1)} por cada 1`, "rgba(40,46,58,.96)", "#fff");
      // agarraderas (dedo): píldoras a la derecha
      const grip = (yy, col, txt) => { ctx.fillStyle = col; ctx.beginPath(); ctx.roundRect ? ctx.roundRect(width - 48, yy - 9, 44, 18, 9) : ctx.rect(width - 48, yy - 9, 44, 18); ctx.fill();
        ctx.fillStyle = "#fff"; ctx.font = `700 12px ${FONT}`; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText(txt, width - 26, yy + 0.5); };
      grip(yT, "rgba(22,199,132,.95)", "Obj"); grip(yS, "rgba(240,70,90,.95)", "Stop"); grip(yE, "rgba(80,90,110,.98)", "Entr");
    }
  }
  const prim = new PosPrim();
  /* marcas de precio en el eje derecho (sin texto) para el setup mostrado */
  let axL = [], axKey = "";
  /* marcas del eje de precios: si dos quedan a < 14 px se oculta la menos importante (entrada > stop > objetivo 1 > objetivo 2) */
  function axisDedupe() {
    const keep = [];
    for (const o of axL) {
      const y = candles.priceToCoordinate(o.price), show = y != null && !keep.some((k) => Math.abs(k - y) < 14);
      if (show) keep.push(y);
      if (o.vis !== show) { o.vis = show; try { o.line.applyOptions({ axisLabelVisible: show }); } catch (e) { /* */ } }
    }
  }
  function syncAxis() {
    const v = typeof LY === "undefined" ? [] : shown(), b = v[0], key = b ? [b.entry, b.sl, b.tp, b.tp2 || 0, b.src].join("|") : "";
    if (key === axKey) return; axKey = key;
    axL.forEach((o) => { try { candles.removePriceLine(o.line); } catch (e) { /* */ } }); axL = [];
    if (!b) return;
    const big = b.src === "plan";   // plan de Analizar: nombre junto al precio en el eje
    for (const [pr, col, tt] of [[b.entry, "rgba(200,206,218,.9)", "Entrar"], [b.sl, "rgba(240,70,90,.9)", "Stop (sales)"], [b.tp, "rgba(22,199,132,.9)", "Ganas aquí"], [b.tp2, "rgba(22,199,132,.4)", ""]])
      if (pr > 0) axL.push({ price: pr, vis: true, line: candles.createPriceLine({ price: pr, color: col, lineWidth: 1, lineStyle: 2, lineVisible: false, axisLabelVisible: true, title: big ? tt : "" }) });
  }
  const upd = prim.update.bind(prim); prim.update = () => { try { syncAxis(); axisDedupe(); } catch (e) { /* */ } upd(); };
  chart.timeScale().subscribeVisibleLogicalRangeChange(() => { try { axisDedupe(); } catch (e) { /* */ } });
  setInterval(() => { try { if (axL.length) axisDedupe(); } catch (e) { /* */ } }, 700);   // el eje de precios cambia de escala sin avisar
  let attached = false;
  function attach(on) {
    on = on || SB.length > 0;
    if (on && !attached) { candles.attachPrimitive(prim); attached = true; }
    else if (!on && attached) { candles.detachPrimitive(prim); attached = false; }
  }

  /* ---- HUD (un solo bloque DOM, fuera del lienzo) ---- */
  function hud() {
    const el = $("posHud"); if (!el) return;
    if (!active || !P) { el.hidden = true; return; }
    el.hidden = false;
    const m = metrics(), sg = (v) => $m(v, 2, true), up = P.side > 0;
    el.innerHTML = `<div class="ph-row"><span class="tag ${up ? "up" : "down"}">${up ? "LONG" : "SHORT"}</span>
      <span>Entrada <b>${fmt(P.entry, 1)}</b></span>
      <span class="g">Objetivo <b>${fmt(P.tp, 1)}</b> ${pctS(tradePct(P.side, P.entry, P.tp))} <b>${sg(m.gain)}</b></span>
      <span class="r">Stop <b>${fmt(P.sl, 1)}</b> ${pctS(tradePct(P.side, P.entry, P.sl))} <b>${sg(-m.loss)}</b></span>
      <span>Ganas <b>${m.rr == null ? "—" : m.rr.toFixed(1)}</b> por cada 1 que arriesgas</span>
      <span class="o">Te liquidan en <b>${fmt(m.liq, 0)}</b> (${pctS(tradePct(P.side, P.entry, m.liq), 1)})</span>
      <span class="muted">$${fmt(m.margin, 0)} ×${m.lev} · comisión est. incluida</span></div>
      ${m.liqBeforeSl ? '<div class="msg peligro">Con este apalancamiento te liquidan ANTES de tocar el stop.</div>' : ""}
      <div class="row-btns"><button class="btn" data-pos="flip">⇄ Invertir</button><button class="btn ghost" data-pos="del">Borrar</button></div>`;
  }
  let hudRaf = 0;
  const hudSoon = () => { if (!hudRaf) hudRaf = requestAnimationFrame(() => { hudRaf = 0; hud(); }); };

  function create() {
    const px = state.lastPrice || (state.lastBar && state.lastBar.c); if (!(px > 0)) return;
    const side = calc.side === "short" ? -1 : 1, d = px * 0.003;
    P = { side, entry: px, sl: px - side * d, tp: px + side * 2 * d, t: state.times.length ? state.times[state.times.length - 1] : 0 };
    save();
  }
  function setActive(on) {
    active = on; attach(on);
    if (on && !P) create();
    hud(); prim.update();
  }
  function remove() { P = null; localStorage.removeItem(KEY); prim.update(); hud(); bus.emit("poschange"); }
  function flip() { if (!P) return; P.side = -P.side; P.tp = 2 * P.entry - P.tp; P.sl = 2 * P.entry - P.sl; save(); prim.update(); hud(); }
  document.addEventListener("click", (e) => {
    const b = e.target.closest && e.target.closest("[data-pos]"); if (!b) return;
    const a = b.dataset.pos; if (a === "flip") flip(); else if (a === "del") { remove(); bus.emit("posdeleted"); }
  });

  /* ---- arrastre: ratón y táctil, sin pelear con el desplazamiento de la gráfica ---- */
  const paneW = () => host().clientWidth - (chart.priceScale("right").width() || 0);
  const boxes = () => (active && P ? [P] : []);
  function pick(cx, cy, touch) {
    const all = boxes(); if (!all.length) return null;
    const r = host().getBoundingClientRect(), x = cx - r.left, y = cy - r.top;
    if (x < 0 || x > paneW() || y < 0) return null;
    const tol = touch ? 26 : 9;
    let best = null, bd = 1e9;
    for (const b of all) {
      const pts = { tp: b.tp, sl: b.sl, entry: b.entry }; if (b.tp2) pts.tp2 = b.tp2;
      const i0 = idxOfSec(b.t), xs = i0 < 0 ? 0 : chart.timeScale().logicalToCoordinate(i0), xe = b.t2 ? xRange(b, paneW()).x1 : paneW();
      if (xs != null && (x < xs - 6 || x > xe + 4)) continue;      // solo dentro de la caja
      for (const k in pts) {
        const yy = candles.priceToCoordinate(pts[k]); if (yy == null) continue;
        const nearGrip = x > xe - 56, d = Math.abs(yy - y);
        if (d <= (nearGrip ? tol + 4 : tol) && d < bd) { bd = d; best = { b, k }; }
      }
    }
    return best;
  }
  function begin(h, cy) { const { b, k } = h; drag = { b, k, off: candles.priceToCoordinate(b[k]) - (cy - host().getBoundingClientRect().top), moved: false }; document.body.classList.add("posdrag"); }
  function move(cy) {
    if (!drag) return;
    const b = drag.b, y = cy - host().getBoundingClientRect().top + drag.off, p = candles.coordinateToPrice(y); if (p == null || !(p > 0)) return;
    const s = b.side, minD = b.entry * 0.0002;
    if (drag.k === "entry") { const dtp = b.tp - b.entry, dsl = b.sl - b.entry, d2 = b.tp2 ? b.tp2 - b.entry : 0; b.entry = p; b.tp = p + dtp; b.sl = p + dsl; if (b.tp2) b.tp2 = p + d2; }
    else if (drag.k === "tp") b.tp = s > 0 ? Math.max(p, b.entry + minD) : Math.min(p, b.entry - minD);
    else if (drag.k === "tp2") b.tp2 = s > 0 ? Math.max(p, b.tp + minD) : Math.min(p, b.tp - minD);
    else b.sl = s > 0 ? Math.min(p, b.entry - minD) : Math.max(p, b.entry + minD);
    drag.moved = true; prim.update(); hudSoon();
  }
  function end() { if (!drag) return; const b = drag.b; drag = null; document.body.classList.remove("posdrag"); if (b === P) save(); hud(); }
  const stop = (e) => { e.stopPropagation(); if (e.cancelable) e.preventDefault(); };
  const h = host();
  // ratón / lápiz
  h.addEventListener("pointerdown", (e) => {
    if (e.pointerType === "touch") { if (pick(e.clientX, e.clientY, true)) e.stopPropagation(); return; }
    const k = pick(e.clientX, e.clientY, false); if (!k) return;
    stop(e); begin(k, e.clientY);
  }, true);
  h.addEventListener("mousedown", (e) => { if (drag || pick(e.clientX, e.clientY, false)) stop(e); }, true);
  window.addEventListener("pointermove", (e) => { if (drag && e.pointerType !== "touch") { move(e.clientY); e.stopPropagation(); } }, true);
  h.addEventListener("mousemove", (e) => {
    if (drag) { e.stopPropagation(); return; }
    h.style.cursor = pick(e.clientX, e.clientY, false) ? "ns-resize" : "";
  }, true);
  window.addEventListener("pointerup", (e) => { if (drag && e.pointerType !== "touch") end(); }, true);
  // táctil: touchstart no pasivo; si toca una línea/agarradera se bloquea el desplazamiento de la gráfica
  h.addEventListener("touchstart", (e) => {
    if (e.touches.length !== 1) return;
    const t = e.touches[0], k = pick(t.clientX, t.clientY, true); if (!k) return;
    stop(e); begin(k, t.clientY);
  }, { capture: true, passive: false });
  h.addEventListener("touchmove", (e) => { if (!drag) return; stop(e); move(e.touches[0].clientY); }, { capture: true, passive: false });
  const tend = (e) => { if (drag) { stop(e); end(); } };
  h.addEventListener("touchend", tend, { capture: true, passive: false }); h.addEventListener("touchcancel", tend, { capture: true, passive: false });

  /** Cajas del setup: lista de {side, entry, sl, tp, tp2, t, dash, head, tag, rs:{stop,tp1,tp2}, zona}. Reemplaza las anteriores. */
  function setSetup(list, src) { SBS[src || "pred"] = (list || []).map((b) => ({ ...b, t2: true, src: src || "pred" })); SB = SBS.pred.concat(SBS.plan); attach(active); prim.update(); }
  function clearSetup(src) { if (src) SBS[src] = []; else SBS.pred = []; SB = SBS.pred.concat(SBS.plan); attach(active); prim.update(); }
  /* rango de precios del plan mostrado (entrada, stop, obj 1) para que la escala los incluya */
  const planRange = () => { const b = shown()[0]; return b && b.src === "plan" ? { lo: Math.min(b.entry, b.sl, b.tp), hi: Math.max(b.entry, b.sl, b.tp) } : null; };
  return { planRange, setSetup, clearSetup, get SB() { return SB; }, setActive, remove, flip, get attached() { return attached; }, get P() { return P; }, metrics, prim, hud, create };
})();
