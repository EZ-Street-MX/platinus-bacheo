/* BTC Intelligence — herramienta de posición Long/Short (caja entrada / TP / SL arrastrable con ratón o dedo).
   Usa monto y apalancamiento de la calculadora (calc) y la fórmula de liquidación de btcintel/risk.py (mmr 0,4 %). */
"use strict";
const PosTool = (() => {
  const KEY = "posTool", MMR = 0.004, FEE = 0.0004;   // comisión taker estimada por lado (4 pb, igual que el motor)
  let P = null, active = false, drag = null;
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

  class PosPrim extends Prim {
    constructor() { super("top"); }
    draw(ctx, { width, height }) {
      if (!P) return;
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
      <div class="row-btns"><button class="btn" data-pos="flip">⇄ Invertir</button><button class="btn" data-pos="calc">Usar en calculadora</button><button class="btn ghost" data-pos="del">Borrar</button></div>`;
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
  function useCalc() {
    if (!P) return;
    calc.side = P.side > 0 ? "long" : "short";
    document.querySelectorAll("#cSide button").forEach((b) => b.classList.toggle("on", b.dataset.side === calc.side));
    calcChanged(); showTab("assist");
    const c = $("calc"); if (c && c.scrollIntoView) c.scrollIntoView({ block: "center", behavior: "smooth" });
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest && e.target.closest("[data-pos]"); if (!b) return;
    const a = b.dataset.pos; if (a === "flip") flip(); else if (a === "calc") useCalc(); else if (a === "del") { remove(); bus.emit("posdeleted"); }
  });
  // la calculadora cambió (monto/apalancamiento): refresca etiquetas
  ["cMargin", "cLev"].forEach((id) => $(id).addEventListener("input", () => { prim.update(); hudSoon(); }));

  /* ---- arrastre: ratón y táctil, sin pelear con el desplazamiento de la gráfica ---- */
  const paneW = () => host().clientWidth - (chart.priceScale("right").width() || 0);
  function pick(cx, cy, touch) {
    if (!active || !P) return null;
    const r = host().getBoundingClientRect(), x = cx - r.left, y = cy - r.top;
    if (x < 0 || x > paneW() || y < 0) return null;
    const tol = touch ? 26 : 9, pts = { tp: P.tp, sl: P.sl, entry: P.entry };
    let best = null, bd = 1e9;
    for (const k in pts) {
      const yy = candles.priceToCoordinate(pts[k]); if (yy == null) continue;
      const nearGrip = x > paneW() - 56, d = Math.abs(yy - y);
      if (d <= (nearGrip ? tol + 4 : tol) && d < bd) { bd = d; best = k; }
    }
    if (best && x < paneW() - 56) {   // en el cuerpo de la línea solo dentro de la caja (a la derecha de su inicio)
      const i0 = idxOfSec(P.t), xs = i0 < 0 ? 0 : chart.timeScale().logicalToCoordinate(i0);
      if (xs != null && x < xs - 6) return null;
    }
    return best;
  }
  function begin(k, cy) { drag = { k, off: candles.priceToCoordinate(P[k]) - (cy - host().getBoundingClientRect().top), moved: false }; document.body.classList.add("posdrag"); }
  function move(cy) {
    if (!drag) return;
    const y = cy - host().getBoundingClientRect().top + drag.off, p = candles.coordinateToPrice(y); if (p == null || !(p > 0)) return;
    const s = P.side, minD = P.entry * 0.0002;
    if (drag.k === "entry") { const dtp = P.tp - P.entry, dsl = P.sl - P.entry; P.entry = p; P.tp = p + dtp; P.sl = p + dsl; }
    else if (drag.k === "tp") P.tp = s > 0 ? Math.max(p, P.entry + minD) : Math.min(p, P.entry - minD);
    else P.sl = s > 0 ? Math.min(p, P.entry - minD) : Math.max(p, P.entry + minD);
    drag.moved = true; prim.update(); hudSoon();
  }
  function end() { if (!drag) return; drag = null; document.body.classList.remove("posdrag"); save(); hud(); }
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

  return { setActive, remove, flip, useCalc, get P() { return P; }, metrics, prim, hud, create };
})();
