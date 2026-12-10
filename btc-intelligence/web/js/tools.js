/* BTC Intelligence — barra de herramientas de la gráfica, paneles (CVD / OI / MACD), datos de las herramientas y radar.
   Orden de carga: app.js, prims.js, position.js, tools.js. Los dibujos viven en prims.js / position.js. */
"use strict";
(() => {
  const TOOLS = [
    { k: "cvd", ic: "∿", lb: "Compras menos ventas (CVD)" }, { k: "oi", ic: "◔", lb: "Contratos abiertos (OI)" }, { k: "macd", ic: "≋", lb: "MACD" },
    { k: "vp", ic: "▤", lb: "Volumen por precio" }, { k: "fp", ic: "▦", lb: "Footprint" }, { k: "bub", ic: "●", lb: "Operaciones grandes" },
    { k: "liqE", ic: "▒", lb: "Zonas donde podrían cerrar posiciones (estimado)" }, { k: "liqR", ic: "◆", lb: "Cierres forzados reales" }, { k: "abs", ic: "◇", lb: "Absorción" }, { k: "pos", ic: "⇅", lb: "Mi operación (herramienta)" },
  ];
  const FP_TFS = ["1m", "5m", "15m", "1h"], OI_TFS = ["5m", "15m", "1h"];
  const isOn = (k) => LY.get(k);   // el estado de todas las capas vive en LY (app.js, localStorage "layers4")
  const applied = {}, S = {};   // S[k]: "ok" | "nodata" (endpoint sin datos)
  const D = { bub: [], bubKeys: new Set(), abs: [], liq: [], liqKeys: new Set(), oi: [], supuestos: null, vp: null, macd: [], bigMin: null };
  const P = { bub: new Bubbles(), liqR: new LiqReal(), heat: new LiqHeat(), vp: new VProfile(), fp: new Footprint(), abs: new Absorb() };
  const jget = async (u) => { try { const r = await fetch(u); if (!r.ok) return null; return await r.json(); } catch (e) { return null; } };
  const alignTime = (t) => { const i = idxOfMs(t); return i < 0 ? null : state.times[i]; };

  /* ---------- barra de herramientas ---------- */
  const bar = $("toolbar");
  const btn = (t) => `<button type="button" data-k="${t.k}" aria-pressed="false"><i>${t.ic}</i><span>${t.lb}</span></button>`;
  bar.innerHTML = TOOLS.filter((t) => t.k === "pos").map(btn).join("")
    + `<button type="button" id="layersBtn" aria-expanded="false" aria-controls="layers" title="Capas: enciende o apaga cada elemento de la gráfica"><i>☰</i><span>Capas</span></button>`;
  const lySec = ([g, items]) => `<section><h4>${g}</h4>${items.map(([k, lb]) => `<label class="ly-i"><input type="checkbox" data-ly="${k}"><span>${lb}</span></label>`).join("")}</section>`;
  const lay = document.createElement("div"); lay.id = "layers"; lay.className = "layers-pop"; lay.hidden = true; lay.setAttribute("role", "dialog"); lay.setAttribute("aria-label", "Capas de la gráfica");
  lay.innerHTML = `<div class="ly-h"><b>Capas</b><button type="button" class="ly-x" data-p="close" aria-label="Cerrar">✕</button></div>
    <div class="ly-pre"><button type="button" data-p="min">Mínimo</button><button type="button" data-p="full">Completo</button><button type="button" data-p="reset">Restablecer</button></div>
    <div class="ly-body">${LY.G.filter((g) => !g[2]).map(lySec).join("")}
    <details class="ly-more"><summary>Más</summary>${LY.G.filter((g) => g[2]).map(lySec).join("")}
    <section><h4>Paneles</h4><button type="button" id="paneH" class="ly-b">↕ Alto de los paneles inferiores</button></section></details></div>`;
  document.body.appendChild(lay);
  const lyBack = document.createElement("div"); lyBack.className = "ly-back"; lyBack.hidden = true; document.body.appendChild(lyBack);
  function placeLayers() {
    if (lay.hidden) return;
    if (innerWidth <= 720) { lay.style.top = lay.style.left = ""; return; }
    const r = $("layersBtn").getBoundingClientRect(); lay.style.left = Math.max(8, Math.min(innerWidth - lay.offsetWidth - 8, r.right - lay.offsetWidth)) + "px"; lay.style.top = Math.min(r.bottom + 6, Math.max(8, innerHeight - lay.offsetHeight - 8)) + "px";
  }
  function openLayers(o) { lay.hidden = !o; lyBack.hidden = !o || innerWidth > 720; $("layersBtn").setAttribute("aria-expanded", o ? "true" : "false"); $("layersBtn").classList.toggle("open", o); placeLayers(); }
  $("layersBtn").onclick = () => openLayers(lay.hidden);
  lyBack.onclick = () => openLayers(false);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !lay.hidden) openLayers(false); });
  document.addEventListener("pointerdown", (e) => { if (!lay.hidden && innerWidth > 720 && !lay.contains(e.target) && !e.target.closest("#layersBtn")) openLayers(false); });
  addEventListener("resize", placeLayers);
  lay.addEventListener("change", (e) => { const k = e.target.dataset && e.target.dataset.ly; if (k) LY.set(k, e.target.checked); });
  lay.addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.id === "paneH") { phi = (phi + 1) % PH.length; localStorage.setItem("paneH", phi); layoutPanes(); return; }
    const p = b.dataset.p; if (p === "close") openLayers(false); else if (p === "min" || p === "reset") LY.preset("min"); else if (p === "full") LY.preset("full");
  });
  function paintLy() { lay.querySelectorAll("input[data-ly]").forEach((i) => { i.checked = LY.get(i.dataset.ly); }); }
  const pb = document.querySelector(".predbtns"); if (pb) { pb.classList.add("inbar"); bar.appendChild(pb); }   // 🔮 Predecir / Borrar dibujo (app.js)
  function paintBar() { document.querySelectorAll("#toolbar button[data-k]").forEach((b) => b.setAttribute("aria-pressed", isOn(b.dataset.k) ? "true" : "false")); paintLy(); }
  bar.addEventListener("click", (e) => { const b = e.target.closest("button[data-k]"); if (b) setTool(b.dataset.k, !isOn(b.dataset.k)); });
  function setTool(k, on) { LY.set(k, on); }   // LY avisa a onLayer, que aplica y repinta
  LY.on((k) => { if (k == null) applyAll(); else if (TOOLS.some((t) => t.k === k)) { apply(k); paintBar(); renderNotes(); } else paintLy(); });
  bus.on("posdeleted", () => setTool("pos", false));

  /* ---------- paneles inferiores ---------- */
  const PH = [90, 130, 190]; let phi = Math.min(PH.length - 1, +(localStorage.getItem("paneH") || 1));
  function layoutPanes() {
    const panes = chart.panes(), n = panes.length - 1, host = $("chart");
    host.style.height = n > 0 ? ((innerWidth <= 720 ? 400 : 540) + n * PH[phi]) + "px" : "";
    const set = () => panes.forEach((p, i) => { if (i > 0) { try { p.setHeight(PH[phi]); } catch (e) { /* */ } } });
    set(); setTimeout(set, 80); setTimeout(set, 300);
  }
  bus.on("panes", () => layoutPanes());
  let oiS = null, macdS = null;
  function oiData() {
    const out = [];
    for (const p of D.oi) { const t = alignTime(p[0]); if (t == null || p[1] == null) continue; if (out.length && out[out.length - 1].time === t) out[out.length - 1].value = p[1]; else out.push({ time: t, value: p[1] }); }
    return out;
  }
  function setOi() {
    if (!oiS) return;
    const d = oiData(); oiS.setData(d);
    if (d.length > 1) { const dp = (d[d.length - 1].value / d[0].value - 1) * 100; D.oiDelta = dp; oiS.applyOptions({ title: `OI ${dp >= 0 ? "+" : "−"}${Math.abs(dp).toFixed(2)} %` }); }
    else D.oiDelta = null;
    renderNotes();
  }
  function macdData() {
    const m = [], s = [], h = [];
    for (const p of D.macd) {
      const t = alignTime(p[0]); if (t == null) continue;
      if (m.length && m[m.length - 1].time === t) { m.pop(); s.pop(); h.pop(); }
      m.push({ time: t, value: p[1] }); s.push({ time: t, value: p[2] });
      h.push({ time: t, value: p[3], color: p[3] >= 0 ? "rgba(22,199,132,.75)" : "rgba(240,70,90,.75)" });
    }
    return { m, s, h };
  }
  function setMacd() {
    if (!macdS) return;
    const { m, s, h } = macdData(); macdS.h.setData(h); macdS.m.setData(m); macdS.s.setData(s);
  }

  /* ---------- carga de datos ---------- */
  const lineO = (color) => ({ color, lineWidth: 2, lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false });
  async function load(k) {
    if (!isOn(k)) return;
    const tf = state.tf;
    if (k === "oi") {
      if (!OI_TFS.includes(tf)) { S.oi = "notf"; D.oi = []; D.oiDelta = null; setOi(); renderNotes(); return; }   // el servidor solo tiene 5m/15m/1h: sin petición (evita HTTP 400)
      const j = await jget(`/api/oi?tf=${tf}&limit=600`); if (tf !== state.tf) return;
      S.oi = j && j.points ? "ok" : "nodata"; if (j && j.points) { D.oi = j.points; setOi(); }
    } else if (k === "macd") {
      const j = await jget(`/api/macd?tf=${tf}&limit=600`); if (tf !== state.tf) return;
      S.macd = j && j.points ? "ok" : "nodata"; if (j && j.points) { D.macd = j.points; setMacd(); }
    } else if (k === "fp") {
      if (!FP_TFS.includes(tf)) { S.fp = "notf"; P.fp.unavail = true; P.fp.map.clear(); P.fp.update(); renderNotes(); return; }   // footprint solo 1m/5m/15m/1h
      P.fp.unavail = false;
      const j = await jget(`/api/footprint?tf=${tf}&limit=400`); if (tf !== state.tf) return;
      S.fp = j && j.bars ? "ok" : "nodata"; if (j && j.bars) { P.fp.setData(j); D.fpDesde = j.desde_ms; }
    } else if (k === "vp") {
      loadVp();
    } else if (k === "bub") {
      const j = await jget("/api/bigtrades?hours=24"); S.bub = j && j.items ? "ok" : "nodata";
      if (j && j.items) { D.bub = []; D.bubKeys.clear(); D.bigMin = j.min_usd; j.items.forEach(addBub); P.bub.items = D.bub; P.bub.update(); }
    } else if (k === "liqR") {
      const j = await jget("/api/liquidations?hours=24"); S.liqR = j && j.real ? "ok" : "nodata"; D.liqSim = !!(j && j.sintetico);
      if (j && j.real) { D.liq = []; D.liqKeys.clear(); j.real.forEach(addLiq); P.liqR.items = D.liq; P.liqR.update(); }
    } else if (k === "liqE") {
      const j = await jget("/api/liqmap?hours=12"); S.liqE = j && (j.actual || j.historial) ? "ok" : "nodata";
      if (j && S.liqE === "ok") { D.supuestos = j.supuestos; P.heat.setData(j); }
    }
    renderNotes();
  }
  function addBub(it) {
    const key = it.t + "|" + it.price; if (D.bubKeys.has(key)) return; D.bubKeys.add(key);
    D.bub.push({ t: it.t, price: it.price, usd: it.usd, qty: it.qty, sell: /^s|venta/i.test(String(it.side)) || it.sell === true });
    if (D.bub.length > 3000) { const x = D.bub.shift(); D.bubKeys.delete(x.t + "|" + x.price); }
  }
  function addLiq(it) {
    const key = it.t + "|" + it.price + "|" + it.usd; if (D.liqKeys.has(key)) return; D.liqKeys.add(key);
    const side = it.side === "long" || it.side === "short" ? it.side : (it.side === "SELL" ? "long" : "short");   // SELL = largo liquidado
    if (it.sintetico === true || it.venue === "sim") D.liqSim = true;
    D.liq.push({ t: it.t, side, price: it.price, usd: it.usd, qty: it.qty, venue: it.venue, sim: it.sintetico === true || it.venue === "sim" });
    if (D.liq.length > 2000) { const x = D.liq.shift(); D.liqKeys.delete(x.t + "|" + x.price + "|" + x.usd); }
  }
  const nice = (x) => { const p = Math.pow(10, Math.floor(Math.log10(x))), f = x / p; return (f < 1.5 ? 1 : f < 3.5 ? 2 : f < 7.5 ? 5 : 10) * p; };
  let vpT = 0, vpSeq = 0;
  function scheduleVp() { clearTimeout(vpT); if (isOn("vp")) vpT = setTimeout(loadVp, 350); }
  async function loadVp() {
    if (!isOn("vp")) return;
    const ts = chart.timeScale(), vr = ts.getVisibleRange(); if (!vr || !state.times.length) return;
    const tfm = TF_MS[state.tf], first = state.times[0], last = state.times[state.times.length - 1] + tfm / 1000;
    const from = (Math.max(vr.from, first) - TZ) * 1000, to = (Math.min(vr.to, last) - TZ) * 1000 + tfm;
    const top = candles.priceToCoordinate ? candles.coordinateToPrice(0) : null, bot = candles.coordinateToPrice(chart.panes()[0].getHeight());
    const span = top != null && bot != null ? Math.abs(top - bot) : 500, step = Math.max(0.5, nice(span / 60));
    const seq = ++vpSeq, j = await jget(`/api/vprofile?from_ms=${Math.round(from)}&to_ms=${Math.round(to)}&step=${step}`);
    if (seq !== vpSeq) return;
    S.vp = j && j.levels ? "ok" : "nodata"; if (j && j.levels) { D.vp = j; P.vp.setData(j); }
    renderNotes();
  }

  /* ---------- aplicar / quitar ---------- */
  function attach(p, on) { if (on) candles.attachPrimitive(p); else { try { candles.detachPrimitive(p); } catch (e) { /* */ } } }
  function apply(k) {
    const on = isOn(k); if (!!applied[k] === on) return; applied[k] = on;
    if (k === "cvd") ensureCvd(on);
    else if (k === "oi") {
      if (on) { oiS = chart.addSeries(LC.AreaSeries, { lineColor: "#f5b80b", topColor: "rgba(245,184,11,.28)", bottomColor: "rgba(245,184,11,0)", lineWidth: 2, priceLineVisible: false, lastValueVisible: true, title: "OI",
          priceFormat: { type: "custom", minMove: 0.01, formatter: (v) => fmt(v, 0) } }, chart.panes().length); setOi(); load("oi"); }
      else if (oiS) { chart.removeSeries(oiS); oiS = null; }
      bus.emit("panes");
    } else if (k === "macd") {
      if (on) {
        const pi = chart.panes().length;
        macdS = { h: chart.addSeries(LC.HistogramSeries, { priceLineVisible: false, lastValueVisible: false, title: "MACD" }, pi),
          m: chart.addSeries(LC.LineSeries, lineO("#4c8dff"), pi), s: chart.addSeries(LC.LineSeries, lineO("#f5b80b"), pi) };
        setMacd(); load("macd");
      } else if (macdS) { chart.removeSeries(macdS.h); chart.removeSeries(macdS.m); chart.removeSeries(macdS.s); macdS = null; }
      bus.emit("panes");
    } else if (k === "vp") { attach(P.vp, on); if (on) load("vp"); }
    else if (k === "fp") { attach(P.fp, on); if (on) load("fp"); fpDim(); }
    else if (k === "bub") { attach(P.bub, on); if (on) { P.bub.items = D.bub; load("bub"); } }
    else if (k === "liqR") { attach(P.liqR, on); if (on) { P.liqR.items = D.liq; load("liqR"); } }
    else if (k === "liqE") { attach(P.heat, on); if (on) load("liqE"); }
    else if (k === "abs") { attach(P.abs, on); P.abs.items = D.abs; }
    else if (k === "pos") PosTool.setActive(on);
    layoutHeatSides();
  }
  // el perfil de liquidaciones va junto al eje derecho; si el Volume Profile ocupa ese borde, pasa al borde izquierdo
  function layoutHeatSides() { P.heat.profileSide = isOn("vp") ? "left" : "right"; P.heat.update(); }
  function applyAll() { TOOLS.forEach((t) => apply(t.k)); paintBar(); renderNotes(); }
  bus.on("mode", applyAll); applyAll();

  // velas atenuadas cuando el footprint es legible (para ver las celdas)
  let dimmed = false;
  function fpDim() {
    const want = isOn("fp") && barSpacing() >= FP_MIN_PX; if (want === dimmed) return; dimmed = want;
    candles.applyOptions(want ? { upColor: "rgba(22,199,132,.2)", downColor: "rgba(240,70,90,.2)", wickUpColor: "rgba(22,199,132,.55)", wickDownColor: "rgba(240,70,90,.55)" }
      : { upColor: C.up, downColor: C.down, wickUpColor: C.up, wickDownColor: C.down });
  }
  chart.timeScale().subscribeVisibleLogicalRangeChange(() => { fpDim(); scheduleVp(); renderNotes(); });

  bus.on("loaded", (o) => {
    if (o && o.tfChanged) { P.fp.map.clear(); S.fp = undefined; }
    P.heat.dirty = true; P.heat.update();
    ["oi", "macd", "fp", "vp", "liqE"].forEach((k) => { if (applied[k]) load(k); });
    P.bub.update(); P.liqR.update(); fpDim();
  });
  bus.on("newbar", () => { P.heat.dirty = true; P.heat.update(); setOi(); });
  setInterval(() => { if (document.hidden) return; ["liqE", "macd"].forEach((k) => { if (applied[k]) load(k); }); if (applied.oi) load("oi"); }, 30000);

  /* ---------- WebSocket: fp, trade_big, liq, oi ---------- */
  bus.on("ws", (m) => {
    if (m.type === "fp" && applied.fp && m.tf === state.tf && m.bar) { P.fp.put(m.bar); if (D.fpDesde == null) D.fpDesde = m.bar.t; }
    else if (m.type === "trade_big" && m.item) { addBub(m.item); P.bub.update(); }
    else if (m.type === "liq" && m.item) { addLiq(m.item); P.liqR.update(); }
    else if (m.type === "oi" && m.point && applied.oi) {
      const p = Array.isArray(m.point) ? m.point : [m.point.t, m.point.oi_btc, m.point.oi_usd]; D.oi.push(p);
      const t = alignTime(p[0]); if (t != null && oiS && p[1] != null) { try { oiS.update({ time: t, value: p[1] }); } catch (e) { /* */ } }
    }
  });
  // respaldo: si los endpoints nuevos no responden, usa lo que ya viene en el snapshot
  bus.on("snap", (s) => {
    if (applied.bub && S.bub === "nodata" && s.big_trades) { s.big_trades.forEach(addBub); P.bub.items = D.bub; P.bub.update(); }
    if (applied.liqR && S.liqR === "nodata" && s.liquidations) { s.liquidations.forEach(addLiq); P.liqR.items = D.liq; P.liqR.update(); }
    renderRadar(s); renderFlow(s);
  });

  /* ---------- flujo del motor (snapshot.orderflow; tolerante a ausencia) ---------- */
  const num = (v) => (typeof v === "number" && isFinite(v) ? v : null);
  const pick = (o, ks) => { for (const k of ks) if (o && o[k] != null) return o[k]; return undefined; };
  const sideOf = (v) => { const x = String(v == null ? "" : v).toLowerCase(); return /^(b|buy|compra|bid|alcista|long|up)/.test(x) ? "buy" : /^(s|sell|venta|ask|bajista|short|down)/.test(x) ? "sell" : null; };
  function absItems(of) {
    let a = pick(of, ["absorcion", "absorption", "absorciones"]); if (!a) return [];
    if (!Array.isArray(a)) a = [a];
    return a.map((x) => ({ price: num(pick(x, ["precio", "price", "px"])), side: sideOf(pick(x, ["lado", "side"])), t: num(pick(x, ["t", "ts", "t_ms"])) })).filter((x) => x.price != null);
  }
  function flowParts(of) {
    const p = [], ab = absItems(of), a0 = pick(of, ["absorcion", "absorption"]);
    if (ab.length) { const sd = ab[ab.length - 1].side; p.push(sd === "buy" ? "Absorción compradora" : sd === "sell" ? "Absorción vendedora" : "Absorción"); }
    else if (a0 === true || (a0 && typeof a0 === "object" && !Array.isArray(a0) && sideOf(pick(a0, ["lado", "side"])))) { const sd = sideOf(pick(a0, ["lado", "side"])); p.push(sd === "buy" ? "Absorción compradora" : sd === "sell" ? "Absorción vendedora" : "Absorción"); }
    const cv = pick(of, ["cvd_slope", "cvd_pendiente", "cvd_trend", "cvd_dir"]), cn = num(cv);
    const cs = cn != null ? (cn > 0 ? 1 : cn < 0 ? -1 : 0) : (sideOf(cv) === "buy" ? 1 : sideOf(cv) === "sell" ? -1 : /sub|rise|up/i.test(String(cv)) ? 1 : /baj|fall|down/i.test(String(cv)) ? -1 : null);
    if (cs) p.push(cs > 0 ? "CVD sube" : "CVD baja");
    const dv = pick(of, ["divergencia", "divergence"]), ds = typeof dv === "object" && dv ? pick(dv, ["tipo", "type", "lado", "side"]) : dv;
    if (ds && ds !== true && !/^(none|ninguna|no|false|0)$/i.test(String(ds))) p.push("Divergencia " + String(ds).replace(/_/g, " "));
    else if (ds === true) p.push("Divergencia");
    const oi = num(pick(of, ["oi_delta", "oi_change", "oi_pct", "oi_cambio"])); if (oi) p.push(oi > 0 ? "OI ↑" : "OI ↓");
    const dl = num(pick(of, ["delta"])); if (dl && !p.length) p.push(dl > 0 ? "Delta comprador" : "Delta vendedor");
    return p;
  }
  function renderFlow(s) {
    const el = $("heroFlow"); if (!el) return;
    const of = s && s.orderflow;
    let parts = []; try { if (of && typeof of === "object") parts = flowParts(of); } catch (e) { parts = []; }
    el.hidden = !parts.length;
    if (parts.length) {
      const sc = num(pick(of, ["score"])), tag = sc == null ? "" : ` <span class="fl-s ${sc > 0.15 ? "up" : sc < -0.15 ? "down" : ""}" title="Puntaje de flujo [-1, 1]">${sc >= 0 ? "+" : ""}${sc.toFixed(2)}</span>`;
      el.innerHTML = `<b>Flujo:</b> ${parts.map(esc).join(" · ")}${tag}`;
    }
    try { D.abs = of && typeof of === "object" ? absItems(of) : []; } catch (e) { D.abs = []; }
    P.abs.items = D.abs; P.abs.update();
  }

  /* ---------- leyendas fijas ---------- */
  const hm = (ms) => { const d = new Date(ms); return `${p2(d.getHours())}:${p2(d.getMinutes())}`; };
  function renderNotes() {
    const c = [];
    if (applied.liqE) c.push(`<span class="tn est"><i></i>Zonas donde podrían cerrar posiciones: ESTIMADO (modelo, no son datos de Binance)${S.liqE === "nodata" ? " · sin datos" : ""}</span><button type="button" id="liqInfoBtn" class="tn-i" title="Supuestos del modelo" aria-label="Supuestos del modelo">ⓘ</button>`);
    if (applied.liqR) c.push(D.liqSim ? `<span class="tn sim"><i></i>Cierres forzados SIMULADOS · datos sintéticos, no son reales</span>` : `<span class="tn real"><i></i>Cierres forzados REALES · Binance/Bybit${S.liqR === "nodata" ? " · sin datos" : ""}</span>`);
    if (applied.bub) c.push(`<span class="tn bub"><i class="b"></i>compra agresiva <i class="s"></i>venta agresiva${D.bigMin ? ` · ≥ ${usd(D.bigMin)}` : ""}</span>`);
    if (applied.fp) c.push(`<span class="tn fp">${S.fp === "notf" ? "Footprint: no disponible en esta temporalidad" : S.fp === "nodata" ? "footprint: sin datos" : barSpacing() < FP_MIN_PX ? "acerca para ver el footprint" : "footprint"}${D.fpDesde ? ` · desde ${hm(D.fpDesde)} (antes no hay datos)` : ""}</span>`);
    if (applied.vp) c.push(`<span class="tn vp">${S.vp === "nodata" ? "volumen por precio: sin datos" : D.vp ? `Volumen por precio · fuente: ${D.vp.fuente === "velas" ? "velas (aproximado)" : esc(D.vp.fuente || "ticks")}` : "volumen por precio…"}</span>`);
    if (applied.oi) c.push(`<span class="tn oi">${S.oi === "notf" ? "Contratos abiertos: no disponible en esta temporalidad" : S.oi === "nodata" ? "Contratos abiertos: sin datos" : D.oiDelta != null ? `Contratos abiertos ${D.oiDelta >= 0 ? "+" : "−"}${Math.abs(D.oiDelta).toFixed(2)} % (periodo cargado)` : "Contratos abiertos…"}</span>`);
    $("toolNotes").innerHTML = c.join("");
    $("toolNotes").hidden = !c.length;
  }
  $("toolNotes").addEventListener("click", (e) => {
    if (!e.target.closest("#liqInfoBtn")) return;
    const el = $("liqInfo"); el.hidden = !el.hidden; if (el.hidden) return;
    const sp = D.supuestos, li = Array.isArray(sp) ? sp : sp && typeof sp === "object" ? Object.entries(sp).map(([a, b]) => `${a}: ${typeof b === "object" ? JSON.stringify(b) : b}`) : sp ? [String(sp)] : ["El servidor no entregó los supuestos."];
    el.innerHTML = `<b>Zonas donde podrían cerrar posiciones (ESTIMADO)</b><p class="muted small">Modelo propio a partir de open interest y operaciones. No son datos medidos de Binance.</p><ul>${li.map((x) => `<li>${esc(x)}</li>`).join("")}</ul><button type="button" class="btn" id="liqInfoClose">Cerrar</button>`;
  });
  $("liqInfo").addEventListener("click", (e) => { if (e.target.id === "liqInfoClose") $("liqInfo").hidden = true; });

  /* ---------- tooltip al tocar / pasar sobre burbujas y liquidaciones ---------- */
  const tip = $("chartTip"); let pinned = 0;
  function showTip(pt, click) {
    if (!pt) { if (!pinned || Date.now() - pinned > 4000) tip.hidden = true; return; }
    let best = null, bd = 1e9;
    for (const h of [...P.bub.hits, ...P.liqR.hits]) { const d = Math.hypot(h.x - pt.x, h.y - pt.y); if (d <= h.r + (click ? 14 : 5) && d < bd) { bd = d; best = h; } }
    let html = null, bx = pt.x, by = pt.y;
    if (best) {
      const it = best.it, when = hhmmss(it.t); bx = best.x; by = best.y;
      html = best.liq
        ? `<b style="color:rgb(${it.side === "long" ? COL.liqLong : COL.liqShort})">${it.sim || D.liqSim ? "LIQUIDACIÓN SIMULADA" : "LIQUIDACIÓN REAL"}</b><br>${it.side === "long" ? "Largo liquidado" : "Corto liquidado"}${it.venue ? " · " + esc(it.venue) : ""}<br>${when} · ${fmt(it.price, 1)} · <b>${usd(it.usd)}</b>`
        : `<b style="color:rgb(${it.sell ? COL.sell : COL.buy})">${it.sell ? "VENTA agresiva" : "COMPRA agresiva"}</b><br>${when} · ${fmt(it.price, 1)} · <b>${usd(it.usd)}</b>`;
    } else {   // razones de líneas y zonas: solo al tocar / pasar el cursor
      const ln = levelPrim.rects.find((r) => Math.abs(r.y - pt.y) <= (click ? 9 : 4)), zn = microZ.rects.find((r) => pt.y >= r.y1 - 2 && pt.y <= r.y2 + 2);
      const t = ln ? ln.tip : zn ? zn.tip : null; if (t) html = esc(t);
    }
    if (!html) { if (click || !pinned || Date.now() - pinned > 4000) tip.hidden = true; return; }
    tip.innerHTML = html; tip.hidden = false;
    const w = tip.offsetWidth, hh = tip.offsetHeight, W = $("chart").clientWidth;
    tip.style.left = Math.max(4, Math.min(W - w - 70, bx + 14)) + "px"; tip.style.top = Math.max(4, by - hh - 12 < 4 ? by + 16 : by - hh - 12) + "px";
    if (click) pinned = Date.now();
  }
  chart.subscribeClick((p) => showTip(p.point, true));
  chart.subscribeCrosshairMove((p) => { if (p.point && p.sourceEvent && p.sourceEvent.pointerType === "touch") return; showTip(p.point, false); });

  /* ---------- radar de movimientos bruscos (reutiliza las señales existentes) ---------- */
  const ORDER = ["30s", "1m", "5m", "15m", "1h"];
  function radarItems(list, kind) {
    return list.slice().sort((a, b) => b[1].intensity - a[1].intensity).slice(0, 3).map(([h, x]) => {
      let ev = (x.pro || []).filter((e) => e.kind === kind); if (!ev.length) ev = x.pro || [];
      const col = x.bias === "alcista" ? "alcista" : "bajista";
      return `<div class="rd-i"><div class="rd-r"><span class="hz">${h}</span><span class="chip ${col}">${x.bias}</span><span class="muted small">puntaje ${x.intensity}/100</span></div>
        <ul>${ev.slice(0, 2).map((e) => `<li>${esc(e.text)}</li>`).join("") || '<li class="muted">sin evidencias detalladas</li>'}</ul></div>`;
    }).join("");
  }
  function renderRadar(s) {
    const sg = s.signals || {}, A = [], B = [];
    for (const h of ORDER) {
      const x = sg[h]; if (!x || x.bias === "neutral") continue;
      if (x.phase === "anticipacion" || x.phase === "formandose") A.push([h, x]); else if (x.phase === "en_curso") B.push([h, x]);
    }
    let html = "";
    if (A.length) html += `<div class="rd rd-a"><div class="rd-h"><b>ANTICIPACIÓN</b> <span>(aún no empieza)</span></div>${radarItems(A, "anticipa")}</div>`;
    if (B.length) html += `<div class="rd rd-b"><div class="rd-h"><b>YA EN MARCHA</b> <span>(el movimiento ya empezó)</span></div>${radarItems(B, "confirma")}</div>`;
    if (!html) html = `<div class="rd rd-0"><b>Radar</b> · sin anticipaciones ni movimientos bruscos ahora</div>`;
    else html += `<div class="rd-f muted">El puntaje (0–100) mide intensidad de las evidencias; no es una probabilidad.</div>`;
    $("radar").innerHTML = html;
  }

  /* cono de rango (prims.js RangeBand): visible solo con Predecir activo y snapshot.rango válido */
  const microZ = new MicroZones(); candles.attachPrimitive(microZ); window.microRefresh = () => { microZ.zones = microShown(); microZ.update(); };
  const levelPrim = new LevelLines(); candles.attachPrimitive(levelPrim); window.levelPrim = levelPrim; rebuildLines();
  const rangeBand = new RangeBand(); candles.attachPrimitive(rangeBand); window.rangeBand = rangeBand; const rbRefresh = () => { try { rangeBand.space(); } catch (e) { /* */ } rangeBand.update(); }; window.rbRefresh = rbRefresh; setInterval(rbRefresh, 2000);
  document.addEventListener("click", () => setTimeout(rbRefresh, 300));

  paintBar(); renderNotes();
  window.__tools = { P, D, S, applied, isOn, setTool };   // depuración y pruebas
})();
