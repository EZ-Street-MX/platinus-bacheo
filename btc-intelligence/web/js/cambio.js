/* Marcas de "posible cambio" (snapshot.cambio, btcintel/cambio.py): ▼ amarilla = posible techo, ▲ amarilla = posible piso.
   Se calculan en el servidor al cierre de cada vela 1m. Solo las 3 más recientes; el texto medido va en el tooltip al tocar/pasar.
   Validación (docs/research/cambio.md): ninguna señal superó al azar -> solo la confluencia, como "marca visual, sin ventaja comprobada".
   Capa "cambio" del menú Capas (Esencial). Las marcas se pintan con el markersApi de app.js (refreshMarkers llama a window.cambioMk). */
(() => {
  if (typeof chart === "undefined" || typeof state === "undefined") return;
  const AMA = "#f5c518", MAXV = 3, TFMAX = 300_000;
  const lista = () => ((state.snap && state.snap.cambio) || []).slice(-MAXV);
  const bucket = (t) => { const tf = TF_MS[state.tf] || 6e4; return ct(t - (t % tf)); };
  window.cambioMk = () => {
    if ((TF_MS[state.tf] || 6e4) > TFMAX) return [];
    return lista().map((m) => {
      const techo = m.lado === "posible techo";
      return { time: bucket(m.t), position: techo ? "aboveBar" : "belowBar", color: AMA, shape: techo ? "arrowDown" : "arrowUp", size: 0.7, text: "" };
    });
  };
  let firma = "";
  bus.on("snap", (s) => {
    const f = JSON.stringify(((s && s.cambio) || []).slice(-MAXV).map((m) => [m.t, m.tipo, m.lado]));
    if (f !== firma) { firma = f; if (typeof refreshMarkers === "function") refreshMarkers(); }
  });
  const esc = (x) => String(x == null ? "" : x).replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch]));
  const tip = document.getElementById("chartTip");
  let pinned = 0;
  const show = (p, click) => {
    if (!tip || !p || !p.point || p.time == null || !LY.get("cambio") || (TF_MS[state.tf] || 6e4) > TFMAX) return;
    const m = lista().filter((x) => bucket(x.t) === p.time).pop();
    if (!m) { if (pinned && Date.now() - pinned > 4000) pinned = 0; return; }
    if (!click && !tip.hidden && Date.now() - pinned < 4000) return;    // no pisa otro tooltip fijado
    tip.innerHTML = `<b>▼▲ ${esc(m.lado)}</b><br><span class="muted">${esc(m.texto)}</span>`.replace("▼▲", m.lado === "posible techo" ? "▼" : "▲");
    tip.hidden = false;
    const W = document.getElementById("chart").clientWidth;
    tip.style.left = Math.max(4, Math.min(W - tip.offsetWidth - 70, p.point.x + 14)) + "px";
    tip.style.top = Math.max(4, p.point.y - tip.offsetHeight - 12 < 4 ? p.point.y + 16 : p.point.y - tip.offsetHeight - 12) + "px";
    if (click) pinned = Date.now();
  };
  chart.subscribeClick((p) => show(p, true));
  chart.subscribeCrosshairMove((p) => { if (p.point && p.sourceEvent && p.sourceEvent.pointerType === "touch") return; show(p, false); });
})();
