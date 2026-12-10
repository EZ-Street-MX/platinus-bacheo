/* Línea de tendencia + canal (snapshot.tendencia_linea, btcintel/trendlines.py): recta extendida a la derecha y canal punteado fino.
   Se recalcula en el servidor solo al cierre de cada vela 5m (con histéresis). GUÍA VISUAL: la cifra solo aparece si una propiedad
   pasó la validación (docs/research/trendlines.md); si no, el tooltip dice "guía visual, sin ventaja comprobada".
   Sin textos sobre las velas: la información va en el tooltip al tocar / pasar sobre la línea. Capa "trend" del menú Capas. */
(() => {
  if (typeof candles === "undefined" || typeof chart === "undefined") return;
  const tfSec = () => (TF_MS[state.tf] || 6e4) / 1000;
  /** Índice lógico fraccional de un instante (ms), también antes de la primera vela cargada o después de la última. */
  const logicalOf = (tms) => {
    const T = state.times, s = ct(tms); if (!T.length) return null;
    if (s < T[0]) return (s - T[0]) / tfSec();
    let lo = 0, hi = T.length - 1;
    while (lo < hi) { const m = (lo + hi + 1) >> 1; if (T[m] <= s) lo = m; else hi = m - 1; }
    return lo + (s - T[lo]) / tfSec();
  };
  class Trend {
    constructor() { this.segs = []; this._req = null; }
    attached(p) { this._req = p.requestUpdate; }
    detached() { this._req = null; }
    update() { if (this._req) this._req(); }
    paneViews() {
      const self = this;
      return [{ zOrder: () => "normal", renderer: () => ({ draw(target) {
        target.useMediaCoordinateSpace(({ context: c, mediaSize }) => { try { self.draw(c, mediaSize); } catch (e) { console.error(e); } });
      } }) }];
    }
    /** Segmento de pantalla de p1 -> p2 extendido hasta el borde derecho; null si no es dibujable. */
    seg(a, b, W) {
      const ts = chart.timeScale(), la = logicalOf(a.t), lb = logicalOf(b.t);
      if (la == null || lb == null || lb <= la) return null;
      const xa = ts.logicalToCoordinate(la), xb = ts.logicalToCoordinate(lb);
      const ya = candles.priceToCoordinate(a.precio), yb = candles.priceToCoordinate(b.precio);
      if ([xa, xb, ya, yb].some((v) => v == null) || xb === xa) return null;
      const m = (yb - ya) / (xb - xa);
      return { x1: xa, y1: ya, x2: W, y2: ya + m * (W - xa), m };
    }
    draw(c, { width }) {
      this.segs = [];
      const L = state.snap && state.snap.tendencia_linea; if (!L || !L.p1 || !L.p2) return;
      const main = this.seg(L.p1, L.p2, width); if (!main) return;
      const col = L.roto ? "rgba(170,176,188,.45)" : "rgba(205,210,220,.8)";
      c.save(); c.lineWidth = 1.5; c.strokeStyle = col; c.setLineDash(L.roto ? [6, 4] : []);
      c.beginPath(); c.moveTo(main.x1, main.y1); c.lineTo(main.x2, main.y2); c.stroke();
      this.segs.push(main);
      const ch = L.canal;
      if (ch && !L.roto) {
        const other = L.lado === "soporte" ? ch.sup : ch.inf, s2 = other && this.seg(other.p1, other.p2, width);
        if (s2) { c.lineWidth = 1; c.strokeStyle = "rgba(205,210,220,.4)"; c.setLineDash([2, 4]); c.beginPath(); c.moveTo(s2.x1, s2.y1); c.lineTo(s2.x2, s2.y2); c.stroke(); this.segs.push(s2); }
      }
      c.restore();
    }
    near(pt, tol) {
      return this.segs.some((s) => pt.x >= s.x1 - tol && Math.abs(s.y1 + s.m * (pt.x - s.x1) - pt.y) <= tol);
    }
  }
  const prim = new Trend();
  let attached = false;
  const fmtP = (p) => Math.round(p).toLocaleString("en-US");
  const tipHtml = (L) => {
    const e = L.estadistica || {}, tipo = { alcista: "alcista", bajista: "bajista", lateral: "lateral" }[L.tipo] || L.tipo;
    const st = e.validada ? (e.items || []).map((i) => `${esc(i.texto)} (n=${i.n}, IC95 ${esc((i.ic95 || []).join("–"))})`).join("<br>") : esc(e.texto || "guía visual, sin ventaja comprobada");
    return `<b>Línea de tendencia ${esc(tipo)}</b> · ${L.lado === "soporte" ? "por debajo (soporte)" : "por encima (resistencia)"}${L.roto ? " · <b>rota</b>" : ""}<br>`
      + `${L.toques} toques · pendiente ${L.pendiente_pct_h >= 0 ? "+" : ""}${L.pendiente_pct_h.toFixed(2)} %/h · ahora en ${fmtP(L.p2.precio)}<br>`
      + `<span class="muted">${st}</span>${e.duracion ? `<br><span class="muted">${esc(e.duracion)}</span>` : ""}`;
  };
  const tip = document.getElementById("chartTip");
  let pinned = 0;
  const show = (pt, click) => {
    const L = state.snap && state.snap.tendencia_linea;
    if (!attached || !tip || !pt || !L || !prim.near(pt, click ? 10 : 5)) { if (pinned && Date.now() - pinned > 4000) pinned = 0; return; }
    if (!click && !tip.hidden && Date.now() - pinned < 4000) return;    // no pisa otro tooltip fijado
    tip.innerHTML = tipHtml(L); tip.hidden = false;
    const W = document.getElementById("chart").clientWidth;
    tip.style.left = Math.max(4, Math.min(W - tip.offsetWidth - 70, pt.x + 14)) + "px";
    tip.style.top = Math.max(4, pt.y - tip.offsetHeight - 12 < 4 ? pt.y + 16 : pt.y - tip.offsetHeight - 12) + "px";
    if (click) pinned = Date.now();
  };
  chart.subscribeClick((p) => show(p.point, true));
  chart.subscribeCrosshairMove((p) => { if (p.point && p.sourceEvent && p.sourceEvent.pointerType === "touch") return; show(p.point, false); });
  const apply = () => {
    const on = typeof LY === "undefined" ? true : LY.get("trend");
    if (on && !attached) { candles.attachPrimitive(prim); attached = true; prim.update(); }
    else if (!on && attached) { try { candles.detachPrimitive(prim); } catch (e) { /* */ } attached = false; }
  };
  setInterval(() => { if (attached) prim.update(); }, 1000);
  if (typeof LY !== "undefined") LY.on((k) => { if (k == null || k === "trend") apply(); });
  apply();
})();
