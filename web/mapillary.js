// Capa de cobertura Mapillary (teselas vectoriales oficiales) + visor oficial MapillaryJS.
// Visor embebido oficial, sin extracción de imágenes. Fotos CC BY-SA, © colaboradores de Mapillary.
// El token (client token) lo entrega el backend en /api/mapa/mapillary/config; nunca está en el repo.
(() => {
  const VG = 'https://unpkg.com/leaflet.vectorgrid@1.3.0/dist/Leaflet.VectorGrid.bundled.min.js';
  const MJS = 'https://unpkg.com/mapillary-js@4.1.2/dist/mapillary.js';
  const MCSS = 'https://unpkg.com/mapillary-js@4.1.2/dist/mapillary.css';
  const ANIO_MIN = 2023;
  const COLORES = {2023: '#1b9e77', 2024: '#e6ab02', 2025: '#d95f02', 2026: '#7570b3'};
  const $ = (id) => document.getElementById(id);
  const anio = (p) => (p && p.captured_at ? new Date(p.captured_at).getUTCFullYear() : null);
  const color = (a) => COLORES[Math.min(Math.max(a, 2023), 2026)];
  const OCULTO = {stroke: false, fill: false, weight: 0, opacity: 0, fillOpacity: 0};
  let token = null, capa = null, viewer = null, cargando = {};

  const script = (src) => cargando[src] || (cargando[src] = new Promise((ok, mal) => {
    const s = document.createElement('script'); s.src = src; s.onload = ok; s.onerror = () => mal(new Error('No se pudo cargar ' + src));
    document.head.appendChild(s);
  }));
  const css = (href) => { const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = href; document.head.appendChild(l); };
  const nota = (t) => { $('mlyWebInfo').textContent = t; };

  function estiloSecuencia(p) {
    const a = anio(p);
    return a && a >= ANIO_MIN ? {weight: 2, color: color(a), opacity: 0.85} : OCULTO;
  }
  function estiloImagen(p, z) {
    const a = anio(p);
    if (!a || a < ANIO_MIN || z < 16) return OCULTO;
    return {radius: z >= 18 ? 5 : 3, fill: true, fillColor: color(a), fillOpacity: 0.95, stroke: true, color: '#fff', weight: 1, opacity: 1};
  }

  async function crearCapa() {
    await script(VG);
    const url = 'https://tiles.mapillary.com/maps/vtp/mly1_public/2/{z}/{x}/{y}?access_token=' + encodeURIComponent(token);
    capa = L.vectorGrid.protobuf(url, {
      rendererFactory: L.canvas.tile, interactive: true, maxNativeZoom: 14, minZoom: 12, maxZoom: 22,
      getFeatureId: (f) => f.properties.id,
      attribution: 'Fotos &copy; <a href="https://www.mapillary.com">Mapillary</a> CC BY-SA',
      vectorTileLayerStyles: {sequence: estiloSecuencia, image: estiloImagen, overview: estiloSecuencia},
    });
    capa.on('click', (e) => {
      const p = e.layer && e.layer.properties;
      if (!p) return;
      const a = anio(p);
      if (!a || a < ANIO_MIN) return;
      const id = p.image_id || p.id;           // en la capa "sequence" el id de imagen es image_id
      if (id) abrirVisor(String(id), p.captured_at);
    });
    return capa;
  }

  async function abrirVisor(id, capturada) {
    const panel = $('mlyPanel');
    panel.hidden = false;
    $('mlyFecha').textContent = capturada ? 'Fecha: ' + new Date(capturada).toISOString().slice(0, 10) : '';
    $('mlyEnlace').href = 'https://www.mapillary.com/app/?pKey=' + encodeURIComponent(id) + '&focus=photo';
    try {
      if (!window.mapillary) { css(MCSS); await script(MJS); }
      if (!viewer) viewer = new mapillary.Viewer({accessToken: token, container: 'mlyVisor', imageId: id});
      else await viewer.moveTo(id);
      viewer.resize && viewer.resize();
    } catch (err) {
      $('mlyFecha').textContent += ' (visor no disponible: ' + err.message + ')';
    }
  }

  async function alternar(on) {
    const map = mapas.A;
    if (!on) { if (capa) map.removeLayer(capa); $('mlyPanel').hidden = true; nota(''); return; }
    try {
      if (!capa) await crearCapa();
      capa.addTo(map);
      nota(map.getZoom() < 12 ? 'Acerque el mapa (zoom ≥ 12) para ver la cobertura; fotos desde 2023.' : 'Cobertura de fotos 2023+.');
    } catch (err) { nota('Error: ' + err.message); $('mlyWebChk').checked = false; }
  }

  async function init() {
    const chk = $('mlyWebChk');
    if (!chk) return;
    let cfg = {disponible: false};
    try { cfg = await (await fetch('/api/mapa/mapillary/config')).json(); } catch (e) { /* sin backend */ }
    if (!cfg.disponible) { chk.disabled = true; nota('sin token Mapillary'); return; }
    token = cfg.token;
    chk.addEventListener('change', () => alternar(chk.checked));
    $('mlyCerrar').addEventListener('click', () => { $('mlyPanel').hidden = true; });
    $('mlyLeyendaWeb').innerHTML = Object.entries(COLORES).map(([a, c]) => `<span style="color:${c}">&#9632;</span> ${a}${a == 2026 ? '+' : ''}`).join(' ');
  }
  init();
})();
