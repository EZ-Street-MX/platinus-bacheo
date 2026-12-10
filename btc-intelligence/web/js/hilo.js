/* Máximo y mínimo del rango VISIBLE, como en Binance: flecha + precio en la vela del máximo y del mínimo.
   Se recalcula al desplazar/zoom y con cada vela nueva. Capa "hilo" del menú Capas. */
(() => {
  if (typeof candles === "undefined" || typeof chart === "undefined") return;
  const fmtP = (p) => p.toLocaleString("en-US", { maximumFractionDigits: p >= 1000 ? 1 : 2 });
  class HiLo {
    constructor() { this.hi = null; this.lo = null; this._req = null; }
    attached(p) { this._req = p.requestUpdate; }
    detached() { this._req = null; }
    update() { if (this._req) this._req(); }
    paneViews() {
      const self = this;
      return [{ zOrder: () => "top", renderer: () => ({ draw(target) {
        target.useMediaCoordinateSpace(({ context: c, mediaSize }) => {
          const ts = chart.timeScale();
          const one = (pt, up) => {
            if (!pt) return;
            const x = ts.timeToCoordinate(pt.time), y = candles.priceToCoordinate(pt.price);
            if (x == null || y == null) return;
            const txt = fmtP(pt.price), left = x > mediaSize.width * 0.6;   // cerca del borde derecho: la etiqueta va a la izquierda
            c.font = "12px system-ui, sans-serif"; c.fillStyle = "#c9d1d9"; c.strokeStyle = "#c9d1d9"; c.lineWidth = 1;
            const yy = up ? y - 6 : y + 6, x2 = left ? x - 18 : x + 18;
            c.beginPath(); c.moveTo(x, up ? y - 2 : y + 2); c.lineTo(x2, yy); c.stroke();
            c.textAlign = left ? "right" : "left"; c.textBaseline = "middle";
            c.fillText(txt, left ? x2 - 3 : x2 + 3, yy);
          };
          one(self.hi, true); one(self.lo, false);
        });
      } }) }];
    }
  }
  const prim = new HiLo();
  let attached = false;
  const recalc = () => {
    if (!attached) return;
    const r = chart.timeScale().getVisibleLogicalRange(), d = candles.data();
    if (!r || !d || !d.length) { prim.hi = prim.lo = null; return prim.update(); }
    const a = Math.max(0, Math.ceil(r.from)), b = Math.min(d.length - 1, Math.floor(r.to));
    let hi = null, lo = null;
    for (let i = a; i <= b; i++) {
      const k = d[i]; if (!k || k.high == null) continue;
      if (!hi || k.high > hi.price) hi = { time: k.time, price: k.high };
      if (!lo || k.low < lo.price) lo = { time: k.time, price: k.low };
    }
    prim.hi = hi; prim.lo = lo; prim.update();
  };
  const apply = () => {
    const on = typeof LY === "undefined" ? true : LY.get("hilo");
    if (on && !attached) { candles.attachPrimitive(prim); attached = true; recalc(); }
    else if (!on && attached) { try { candles.detachPrimitive(prim); } catch (e) { /* */ } attached = false; }
  };
  chart.timeScale().subscribeVisibleLogicalRangeChange(recalc);
  setInterval(recalc, 2000);           // velas nuevas
  if (typeof LY !== "undefined") LY.on((k) => { if (k == null || k === "hilo") apply(); });
  apply();
})();
