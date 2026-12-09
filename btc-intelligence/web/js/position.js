/* BTC Intelligence — herramienta de posición Long/Short (caja entrada / TP / SL arrastrable con ratón o dedo).
   Usa el tamaño automático (calc: margen y apalancamiento recomendados) y la fórmula de liquidación de btcintel/risk.py (mmr 0,4 %). */
"use strict";
const PosTool = (() => {
  const KEY = "posTool", MMR = 0.004, FEE = 0.0004;   // comisión taker estimada por lado (4 pb, igual que el motor)
  let P = null, active = false, drag = null, SB = [], SBS = { pred: [], plan: [] };   // SB: cajas de Predecir ("pred") + "Analizar ahora" ("plan"); no se guardan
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
  const HRS = 36, nf = (v, d = 0) => fmt(v, d), sgn = (v) => (v >= 0 ? "+" : "−");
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
    ctx.fillStyle = "rgba(190,198,212,.9)"; ctx.font = `600 9px ${FONT}`; ctx.textAlign = "left"; ctx.textBaseline = "top";
    ctx.fillText(`zona ${z.zona.dir > 0 ? "demanda" : "oferta"} ${z.zona.tf}`, xa + 3, yy + 2);
  }
  function labelsOf(b, narrow) {
    const m = money(b), pc = (p) => `${sgn(p / b.entry - 1)}${Math.abs((p / b.entry - 1) * 100).toFixed(2)} %`, r = b.rs || {};
    const usd = (v) => `${v >= 0 ? "+" : "−"}$${nf(Math.abs(v), 0)}`;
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
    L.push({ k: "entry", g: 0, t: narrow ? `Entrar ${nf(b.entry)}` : `${head} · ganas ${rr == null ? "—" : rr.toFixed(1)}× lo que arriesgas · Cantidad ${m.q.toFixed(3)} BTC${b.tag ? " · " + b.tag : ""}` });
    L.push({ k: "sl", g: -1, t: narrow ? `Stop ${nf(b.sl)} ${usd(-m.loss)}` : `Salir si pierde: ${nf(b.sl)} (${pc(b.sl)}) · ${usd(-m.loss)}${r.stop ? " · " + r.stop : ""}` });
    return L;
  }
  function drawSetup(ctx, b, width) {
    const y = (p) => candles.priceToCoordinate(p), yE = y(b.entry), yT = y(b.tp), yS = y(b.sl), yT2 = b.tp2 ? y(b.tp2) : null;
    if (yE == null || yT == null || yS == null) return;
    let { x0, x1 } = xRange(b, width);
    const xl = state.times.length ? chart.timeScale().logicalToCoordinate(idxOfSec(state.times[state.times.length - 1])) : null;   // solo a la derecha de la última vela (no tapa velas)
    x0 = Math.max(x0, xl == null ? 0 : xl + 6, width - 150); x1 = width; if (x1 <= x0) return;
    const w = x1 - x0, box = (ya, yb, col) => { ctx.fillStyle = col; ctx.fillRect(x0, Math.min(ya, yb), w, Math.abs(yb - ya)); };
    box(yE, yT, "rgba(22,199,132,.06)"); box(yE, yS, "rgba(240,70,90,.06)");
    const dash = b.dash ? [5, 4] : [];
    const edge = (ya, yb, col) => { ctx.save(); ctx.setLineDash(dash); ctx.strokeStyle = col; ctx.lineWidth = 1; ctx.strokeRect(x0 + .5, Math.min(ya, yb), w - 1, Math.abs(yb - ya)); ctx.restore(); };
    edge(yE, yT, "rgba(22,199,132,.45)"); edge(yE, yS, "rgba(240,70,90,.45)");
    const line = (yy, col, d) => { ctx.save(); ctx.setLineDash(d); ctx.strokeStyle = col; ctx.lineWidth = 1; ctx.globalAlpha = .6; ctx.beginPath(); ctx.moveTo(x0, yy); ctx.lineTo(x1, yy); ctx.stroke(); ctx.restore(); };
    line(yT, "#16c784", []); if (yT2 != null) line(yT2, "#16c784", [3, 3]); line(yS, "#f0465a", []); line(yE, "#e8ebf0", [6, 3]);
    // etiquetas: sin encimarse (>= 17 px entre sí), dentro de la vista y abreviadas si la gráfica es angosta
    const narrow = width < 560, L = labelsOf(b, narrow), ys = { tp2: yT2, tp: yT, entry: yE, sl: yS }, up = b.side > 0;
    L.forEach((l) => { l.y = ys[l.k] + (l.k === "entry" ? 0 : (l.g > 0 ? (up ? -10 : 10) : (up ? 10 : -10))); });
    const order = L.slice().sort((a, c) => a.y - c.y);
    for (let i = 1; i < order.length; i++) if (order[i].y - order[i - 1].y < 17) order[i].y = order[i - 1].y + 17;
    ctx.font = `600 9px ${FONT}`;
    L.forEach((l) => {
      const tw = ctx.measureText(l.t).width + 10, lx = Math.max(4, width - tw - 50);
      if (l.soft) { ctx.save(); ctx.globalAlpha = .55; pill(ctx, lx, l.y, l.t, "rgba(22,199,132,.35)", "#cfeee0"); ctx.restore(); return; }
      ctx.save(); ctx.globalAlpha = .6; pill(ctx, lx, l.y, l.t, l.g > 0 ? "rgba(22,199,132,.55)" : l.g < 0 ? "rgba(240,70,90,.55)" : "rgba(40,46,58,.7)", "#e8ebf0", `600 9px ${FONT}`); ctx.restore();
    });
    // agarraderas (dedo) junto al borde derecho de la caja
    const grip = (yy, col, txt) => { const gx = Math.max(x0 + 2, x1 - 46); ctx.save(); ctx.globalAlpha = .55; ctx.fillStyle = col; ctx.beginPath(); ctx.roundRect ? ctx.roundRect(gx, yy - 11, 44, 22, 11) : ctx.rect(gx, yy - 11, 44, 22); ctx.fill();
      ctx.fillStyle = "#fff"; ctx.font = `700 11px ${FONT}`; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText("⇅ " + txt, gx + 22, yy + 0.5); ctx.restore(); };
    grip(yT, "rgba(22,199,132,.95)", "TP"); grip(yS, "rgba(240,70,90,.95)", "SL"); grip(yE, "rgba(80,90,110,.98)", "E");
  }

  class PosPrim extends Prim {
    constructor() { super("top"); }
    draw(ctx, { width, height }) {
      for (const z of SB) if (z.zona && LY.get(layerOf(z))) drawZone(ctx, z, width);
      for (const b of SB) if (LY.get(layerOf(b))) drawSetup(ctx, b, width);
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
      const yL = y(m.liq); if (yL != null && yL > 0 && yL < height) { line(yL, "#ff8c1a", 1, [2, 3]); pill(ctx, x0 + 6, yL, `liq ≈ ${fmt(m.liq, 0)}`, "rgba(255,140,26,.9)", "#111"); }
      // etiquetas (a la izquierda de la caja, siempre visibles aunque la caja empiece fuera de la vista)
      const lx = Math.min(Math.max(x0, 0) + 6, Math.max(6, width - 230));
      const sg = (v) => (v >= 0 ? "+" : "−") + "$" + fmt(Math.abs(v), 2);
      pill(ctx, lx, yT + (up ? 11 : -11), `TP ${m.tpPct >= 0 ? "+" : ""}${m.tpPct.toFixed(2)}% · ${sg(m.gain)}`, "rgba(22,199,132,.95)", "#06140d");
      pill(ctx, lx, yS + (up ? -11 : 11), `SL ${m.slPct >= 0 ? "+" : ""}${m.slPct.toFixed(2)}% · ${sg(-m.loss)}`, "rgba(240,70,90,.95)", "#fff");
      pill(ctx, lx, yE - 0, `${up ? "LONG" : "SHORT"} ×${m.lev} · R:R ${m.rr == null ? "—" : m.rr.toFixed(2)}`, "rgba(40,46,58,.96)", "#fff");
      // agarraderas (dedo): píldoras a la derecha
      const grip = (yy, col, txt) => { ctx.fillStyle = col; ctx.beginPath(); ctx.roundRect ? ctx.roundRect(width - 50, yy - 11, 44, 22, 11) : ctx.rect(width - 50, yy - 11, 44, 22); ctx.fill();
        ctx.fillStyle = "#fff"; ctx.font = `700 11px ${FONT}`; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText("⇅ " + txt, width - 28, yy + 0.5); };
      grip(yT, "rgba(22,199,132,.95)", "TP"); grip(yS, "rgba(240,70,90,.95)", "SL"); grip(yE, "rgba(80,90,110,.98)", "E");
    }
  }
  const prim = new PosPrim();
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
    const m = metrics(), sg = (v) => (v >= 0 ? "+" : "−") + "$" + fmt(Math.abs(v), 2), up = P.side > 0;
    el.innerHTML = `<div class="ph-row"><span class="tag ${up ? "up" : "down"}">${up ? "LONG" : "SHORT"}</span>
      <span>Entrada <b>${fmt(P.entry, 1)}</b></span>
      <span class="g">TP <b>${fmt(P.tp, 1)}</b> ${m.tpPct >= 0 ? "+" : ""}${m.tpPct.toFixed(2)}% <b>${sg(m.gain)}</b></span>
      <span class="r">SL <b>${fmt(P.sl, 1)}</b> ${m.slPct >= 0 ? "+" : ""}${m.slPct.toFixed(2)}% <b>${sg(-m.loss)}</b></span>
      <span>R:R <b>${m.rr == null ? "—" : m.rr.toFixed(2)}</b></span>
      <span class="o">Liq ≈ <b>${fmt(m.liq, 0)}</b> (${m.liqPct >= 0 ? "+" : ""}${m.liqPct.toFixed(1)}%)</span>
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
  const boxes = () => (active && P ? [P] : []).concat(SB.filter((b) => LY.get(layerOf(b))));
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
  return { setSetup, clearSetup, get SB() { return SB; }, setActive, remove, flip, get attached() { return attached; }, get P() { return P; }, metrics, prim, hud, create };
})();
