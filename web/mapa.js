'use strict';
// Mapa de diagnóstico: buscador de vías, resumen, categorías 2010, fotos de calle 2023+, vista Ciudad y exportación.
// Contrato de datos: docs/contrato-diagnostico.md
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = (n) => (n == null || n === '' || isNaN(n)) ? '—' : Number(n).toLocaleString('es-MX', {maximumFractionDigits: 1});
const norm = (s) => String(s ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/\bboulevard\b/g, 'bulevar').trim();
const CATS = [
  ['medido', 'Medido (asfalto observado)', '#2e9e4f'], ['inferido', 'Inferido con evidencia', '#f2c230'],
  ['estimado', 'Estimado (no es medición)', '#f08a24'], ['incierto', 'Incierto', '#8a8f98'],
  ['excluido', 'Rechazado / ajeno (excluido)', '#d63a3a'],
];
const COLOR = Object.fromEntries(CATS.map((c) => [c[0], c[2]]));
const ATRIB = '&copy; Colaboradores de <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions">CARTO</a>';
const ANIO_MIN = 2023;
const mapas = {};
let datos = {A: null, B: null}, vias = [], mly = null, cob = null, capaAncho = null, capaCob = null, s2 = null, capaS2 = null, rec = null, capaRec = null, resumen = null, cargaId = 0;

function setStatus(m, cls = '') { const s = $('status'); s.className = cls; s.textContent = m; }
const get = async (url) => { const r = await fetch(url); if (!r.ok) throw new Error(r.status === 404 ? '404' : 'Error ' + r.status); return r.json(); };

function crearMapa(el) {
  const m = L.map(el, {zoomControl: true}).setView([29.0892, -110.9613], 12);
  // CARTO Voyager (datos OSM, uso libre con atribución); sin Google/Bing/Mapbox/Esri.
  const carto = L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', {maxZoom: 20, subdomains: 'abcd', attribution: ATRIB}).addTo(m);
  controlImagenes(m, carto);
  m.grupo = L.layerGroup().addTo(m);
  return m;
}
mapas.A = crearMapa('mapA');

function sincronizar(a, b) {
  let lock = false;
  const seguir = (o, d) => o.on('move', () => { if (lock) return; lock = true; d.setView(o.getCenter(), o.getZoom(), {animate: false}); lock = false; });
  seguir(a, b); seguir(b, a);
}

// --- Diagnóstico por polígono ---
function propsFeature(v, cat, f) {
  const meta = (v.categorias_meta || {})[cat] || {};
  return Object.assign({categoria: cat, modo: meta.modo, fuente: meta.fuente, fecha: meta.fecha}, f.properties || {});
}

function diagnostico(p) {
  const f = (k) => (p[k] == null || p[k] === '' ? null : p[k]);
  const lista = (x) => Array.isArray(x) ? x.join(', ') : (x && typeof x === 'object' ? Object.entries(x).map(([k, val]) => `${k}: ${val}`).join('; ') : x);
  const sinDiag = p.categoria === 'incierto' ? '<i>sin diagnóstico</i>' : '—';
  const fila = (k, v) => `<dt>${k}</dt><dd>${v}</dd>`;
  const conf = f('confianza');
  $('diag').innerHTML = '<h2>Diagnóstico</h2>' + `<p><span class="sw" style="background:${COLOR[p.categoria] || '#999'}"></span><b>${esc(p.categoria)}</b>${p.motor ? ' · motor ' + esc(p.motor) : ''}</p><dl>` +
    fila('Causa', f('causa') ? esc(p.causa) : sinDiag) +
    fila('Métodos intentados', f('metodos') ? esc(lista(p.metodos)) : sinDiag) +
    fila('Acuerdo de modelos', f('acuerdo') != null ? esc(lista(p.acuerdo)) : sinDiag) +
    fila('Confianza', conf != null ? (typeof conf === 'number' ? fmt(conf * 100) + ' %' : esc(conf)) : '—') +
    fila('Fuente de imagen', esc(f('fuente') || '—')) + fila('Fecha de imagen', esc(f('fecha') || '—')) +
    fila('Modo', esc(f('modo') || '—')) + '</dl>';
}
const diagVacio = () => { $('diag').innerHTML = '<h2>Diagnóstico</h2><p class="small">Toque un polígono del mapa.</p>'; };

function dibujar(m, v, motor, contorno) {
  const gc = v.geometrias_categorias || {};
  for (const [cat] of CATS) {
    if (!gc[cat]) continue;
    const capa = L.geoJSON(gc[cat], contorno
      ? {interactive: false, style: {color: '#1d4ed8', weight: 2, dashArray: '5 4', fill: false}}
      : {style: {color: COLOR[cat], weight: 1.2, fillColor: COLOR[cat], fillOpacity: cat === 'excluido' ? .35 : .6},
         onEachFeature: (f, l) => {
           const p = Object.assign(propsFeature(v, cat, f), {motor});
           l.on('click', () => diagnostico(p));
           l.bindTooltip(cat, {sticky: true});
         }});
    capa.addTo(m.grupo);
  }
}

// --- Comparación de motores (solo si hay motor B) ---
function leyendaComparacion() {
  const va = datos.A?.vialidades?.[0], vb = datos.B?.vialidades?.[0];
  $('leyenda').hidden = !vb;
  if (!vb) return;
  const m2 = (v, c) => v?.m2_por_categoria?.[c];
  let h = '<h2>Comparación de motores (m²)</h2><table><tr><th>Categoría</th><th>A</th><th>B</th><th>B−A</th></tr>';
  for (const [c, t, col] of CATS) {
    h += `<tr><td><span class="sw" style="background:${col}"></span>${t}</td><td>${fmt(m2(va, c))}</td><td>${fmt(m2(vb, c))}</td>` +
      `<td>${m2(va, c) != null && m2(vb, c) != null ? fmt(m2(vb, c) - m2(va, c)) : '—'}</td></tr>`;
  }
  $('leyenda').innerHTML = h + '</table>';
}

var render = function () {
  const lado = $('modo').value === 'lado' && datos.B;
  $('mapas').classList.toggle('lado', !!lado);
  if (lado && !mapas.B) {
    const d = document.createElement('div'); d.id = 'mapB'; $('mapas').appendChild(d);
    mapas.B = crearMapa(d); sincronizar(mapas.A, mapas.B);
  }
  if (mapas.B) mapas.B.getContainer().style.display = lado ? '' : 'none';
  Object.values(mapas).forEach((m) => m.invalidateSize());
  for (const m of Object.values(mapas)) m.grupo.clearLayers();
  const va = datos.A?.vialidades?.[0], vb = datos.B?.vialidades?.[0];
  if (va) dibujar(mapas.A, va, $('motorA').value, false);
  if (vb) lado ? dibujar(mapas.B, vb, $('motorB').value, false) : dibujar(mapas.A, vb, $('motorB').value, true);
  leyendaComparacion();
  dibujarMly();
  pintarResumen();
};

function ajustar() {
  const capas = [...mapas.A.grupo.getLayers(), capaAncho, capaCob, capaS2, capaRec].filter(Boolean);
  const caja = capas.map((l) => l.getBounds?.()).filter((b) => b && b.isValid());
  mapas.A.invalidateSize();
  if (caja.length) mapas.A.fitBounds(caja.reduce((a, b) => a.extend(b)), {padding: [20, 20], maxZoom: 19});
}

// --- Capas de fotos de calle 2023+ ---
const RANGOS = [[0, 4, '#4575b4'], [4, 6, '#74add1'], [6, 8, '#fee090'], [8, 10, '#fdae61'], [10, 14, '#f46d43'], [14, 99, '#a50026']];
const colorAncho = (w) => (RANGOS.find((r) => w >= r[0] && w < r[1]) || RANGOS[RANGOS.length - 1])[2];
const signo = (n) => (n > 0 ? '+' : '') + fmt(n);
const sintetico = (o) => /sint[ée]tic/i.test(JSON.stringify(o));

function popupMly(p) {
  const iv = p.ancho_min_m != null && p.ancho_max_m != null ? ` (${fmt(p.ancho_min_m)}–${fmt(p.ancho_max_m)})` : '';
  let h = `<b>Ancho ${fmt(p.ancho_m)} m</b>${iv}<br>Fecha más reciente: ${esc(p.fecha_mas_reciente || '—')}<br>Fotos: ${esc(p.n_fotos ?? '—')} · Método: ${esc(p.metodo || '—')}` +
    `<br>Confianza: ${p.confianza != null ? fmt(p.confianza * 100) + ' %' : '—'}<br>Material: ${esc(p.material || '—')}`;
  if (p.ancho_motor_2010_m != null) {
    h += `<hr style="margin:4px 0">Motor (imagen ~2010${p.motor_comparado ? ', ' + esc(p.motor_comparado) : ''}): ${fmt(p.ancho_motor_2010_m)} m` +
      (p.dif_m != null ? `<br>Diferencia: ${signo(p.dif_m)} m (${signo(p.dif_pct)} %)` : '');
  }
  return h + (sintetico(p) ? '<br><b>SINTÉTICO (no es medición real)</b>' : '');
}
const reciente = (p, ancho = true) => (!ancho || p.ancho_m != null) && (p.n_fotos || 0) > 0 && parseInt(String(p.fecha_mas_reciente || '').slice(0, 4), 10) >= ANIO_MIN;

function dibujarMly() {
  const m = mapas.A;
  [capaAncho, capaCob].forEach((c) => c && m.removeLayer(c));
  capaAncho = capaCob = null;
  if (mly && $('mlyAncho').checked) {
    capaAncho = L.geoJSON(mly, {
      filter: (f) => f.properties.ancho_m != null,
      style: (f) => ({color: colorAncho(f.properties.ancho_m), weight: 6, opacity: .25 + .75 * Math.min(1, Math.max(0, f.properties.confianza ?? .5)), lineCap: 'butt'}),
      onEachFeature: (f, l) => l.bindPopup(popupMly(f.properties)),
    }).addTo(m);
  }
  const fuenteCob = cob || mly;
  if (fuenteCob && $('mlyCob').checked) {
    capaCob = L.geoJSON(fuenteCob, {
      pointToLayer: (f, ll) => L.circleMarker(ll, {radius: 3}),
      style: (f) => ({color: reciente(f.properties, !cob) ? '#2e9e4f' : '#d63a3a', weight: 4, opacity: .85, dashArray: reciente(f.properties, !cob) ? null : '4 4'}),
      onEachFeature: (f, l) => l.bindTooltip(reciente(f.properties, !cob) ? 'Con foto reciente (' + esc(f.properties.fecha_mas_reciente) + ')' : 'Sin foto reciente', {sticky: true}),
    }).addTo(m);
  }
  let l = '';
  if (capaAncho) l += '<b>Ancho (m)</b> · opacidad = confianza<br>' + RANGOS.map((r) => `<span class="sw" style="background:${r[2]}"></span>${r[0]}–${r[1] === 99 ? '+' : r[1]} `).join('');
  if (capaCob) l += '<br><span class="sw" style="background:#2e9e4f"></span>con foto 2023+ <span class="sw" style="background:#d63a3a"></span>sin foto reciente';
  $('mlyLeyenda').innerHTML = l;
  avisoFecha();
}

// --- Indicio de cambio Sentinel-2 (10 m): heurística, no medición ---
const COLOR_S2 = {sin_cambio: '#9aa5b1', posible_repavimentacion: '#2b83ba', posible_ampliacion: '#e6550d', posible_obra_nueva: '#7b3294', sin_datos: '#d9d9d9'};
const NOM_S2 = {sin_cambio: 'sin cambio', posible_repavimentacion: 'posible repavimentación', posible_ampliacion: 'posible ampliación', posible_obra_nueva: 'posible obra nueva', sin_datos: 'sin datos'};
function dibujarS2() {
  if (capaS2) mapas.A.removeLayer(capaS2);
  capaS2 = null;
  let l = '';
  if (s2 && $('s2Cambio').checked) {
    capaS2 = L.geoJSON(s2, {
      style: (f) => ({color: COLOR_S2[f.properties.clase] || '#999', weight: 5, opacity: f.properties.clase === 'sin_datos' ? .4 : .85, lineCap: 'butt'}),
      onEachFeature: (f, l2) => { const p = f.properties; l2.bindPopup(`<b>${esc(NOM_S2[p.clase] || p.clase)}</b> (indicio, no medición)<br>${esc(p.fecha_antes)} → ${esc(p.fecha_despues)}<br>Δ brillo dentro: ${p.d_brillo_dentro ?? '—'} (z ${p.z_brillo_dentro ?? '—'})<br>Δ NDVI corona: ${p.d_ndvi_corona ?? '—'} (z ${p.z_ndvi_corona ?? '—'})<br>Confianza: ${esc(p.confianza)}<br><span class="small">${esc(p.fuente)}</span>`); },
    }).addTo(mapas.A);
    l = Object.keys(COLOR_S2).map((c) => `<span class="sw" style="background:${COLOR_S2[c]}"></span>${NOM_S2[c]} `).join('') +
      '<br>Cambio 2017→2025 (Sentinel-2, 10 m): indicio, no medición';
  }
  $('s2Leyenda').innerHTML = l;
}

// --- Estimado reciente: tramos que no se ven en 2010; fuente/ancho con intervalo, NO es medición ---
const COLOR_REC = {mapillary: '#d95f02', sentinel2_desmezcla: '#1b9e77', ddv_mgn2020: '#999999'};
function dibujarRec() {
  if (capaRec) mapas.A.removeLayer(capaRec);
  capaRec = null;
  let l = '';
  if (rec && $('recCapa').checked) {
    capaRec = L.geoJSON(rec, {
      style: (f) => f.properties.estado === 'sin_evidencia_calzada'
        ? {color: '#8a8f98', weight: 2, fillOpacity: 0, dashArray: '2 5'}
        : ({color: COLOR_REC[f.properties.fuente] || '#999', weight: 1, fillColor: COLOR_REC[f.properties.fuente] || '#999', fillOpacity: .45, dashArray: '4 3'}),
      onEachFeature: (f, l2) => { const p = f.properties;
        if (p.estado === 'sin_evidencia_calzada') {
          l2.bindPopup('<b>Sin evidencia de calzada</b><br>El ancho disponible no respalda una estimación. El tramo queda fuera de los m² estimados.');
          return;
        }
        l2.bindPopup(`<b>Estimado reciente (no medición 2010)</b><br>Fuente: ${esc(p.fuente)} (${esc(p.fecha)})<br>Método: ${esc(p.metodo)}<br>Ancho: ${p.ancho_m ?? '—'} m (${p.ancho_min_m}–${p.ancho_max_m})<br>m²: ${p.area_m2 ?? '—'} (${p.area_min_m2}–${p.area_max_m2})${p.confianza === 'muy_baja' ? '<br>Confianza muy baja' : ''}`); },
    }).addTo(mapas.A);
    l = Object.keys(COLOR_REC).map((c) => `<span class="sw" style="background:${COLOR_REC[c]}"></span>${c} `).join('') + '<br>Estimado reciente (no medición 2010)';
  }
  $('recLeyenda').innerHTML = l;
}

function avisoFecha() {
  const f = (mly?.features || []).concat(cob?.features || []).map((x) => x.properties.fecha_mas_reciente).filter(Boolean).sort();
  const sint = sintetico(mly?.features || []) || sintetico(cob?.features || []) || sintetico(resumen?.categorias || []);
  const partes = [];
  if (datos.A) partes.push('Polígonos del motor: imagen aérea ~2010 (puede no reflejar obras posteriores)');
  if (capaAncho || capaCob) partes.push('Fotos de calle: ' + (f.length ? `${f[0]} a ${f[f.length - 1]}` : '2023+'));
  $('aviso').innerHTML = '<h2>Fechas de la información</h2>' + (partes.length ? partes.map((x) => `<div>${esc(x)}</div>`).join('') : '<span class="small">Sin capas cargadas.</span>') +
    (sint ? '<div><b>DATOS SINTÉTICOS (no son mediciones reales)</b></div>' : '') +
    '<div class="small">Mapa base © OpenStreetMap / CARTO. Sin validación independiente &lt; 5 %.</div>';
}

// --- Resumen de la vía ---
function pintarResumen() {
  const r = resumen, el = $('resumen');
  if (!r) { el.innerHTML = '<h2>Resumen de la vía</h2><p class="small">Elija una vialidad arriba para ver sus m², fechas y advertencias.</p>'; return; }
  const f = r.fotos || {};
  let h = `<h2>${esc(r.via)}</h2><p class="small">${r.hay_resultado ? 'Resultado del motor «' + esc(r.motor) + '» (guardado, sin recalcular)' : 'Sin resultado del motor guardado'}</p>` +
    '<table><thead><tr><th>Categoría (m²)</th><th>m²</th><th>Imagen</th></tr></thead><tbody>';
  for (const [c, t, col] of CATS) {
    const x = (r.categorias || []).find((y) => y.categoria === c) || {};
    h += `<tr><td><span class="sw" style="background:${col}"></span>${t}</td><td>${fmt(x.m2)}</td><td class="small">${esc(x.fecha || '—')}</td></tr>`;
  }
  h += '</tbody></table>';
  const fuentes = (r.categorias || []).filter((x) => x.fuente);
  if (fuentes.length) h += '<details><summary>Fuente de cada dato</summary><ul class="fuentes">' + fuentes.map((x) => `<li><b>${esc(x.categoria)}</b>: ${esc(x.modo || '')} — ${esc(x.fuente)}</li>`).join('') + '</ul></details>';
  const g = r.rango;
  h += '<h2 style="margin-top:12px">Rango oficial (m²)</h2>' + (g ? `<dl><dt>Rango ${esc(g.motor_inferior || 'v8')} – v5</dt><dd><b>${fmt(g.inferior_m2)} – ${fmt(g.superior_m2)}</b>${g.amplitud_pct == null ? '' : ` (amplitud ${fmt(g.amplitud_pct)} %)`}</dd>` +
    `<dt>Incierto (aparte, no incluido)</dt><dd>${fmt(g.incierto_m2)}</dd>` +
    `<dt>Causas del incierto</dt><dd>${g.causas_incierto ? (g.causas_incierto.length ? g.causas_incierto.map((c) => `${esc(c[0].replace(/_/g, ' '))} ${fmt(c[1])}`).join(' · ') : 'sin desglose') : 'sin desglose por causa para esta vía'}</dd></dl>` +
    `<p class="small">Inferior = motor ${esc(g.motor_inferior || 'v8')} (vigente); superior = motor v5. Causas del incierto: JSON del motor vigente. Total de las 51 sin doble conteo: ver docs/evaluacion. Sin validación independiente &lt; 5 %.</p>` : '<p class="small">Sin rango oficial para esta vía (no es de las 51 prioritarias).</p>');
  h += '<h2 style="margin-top:12px">Fotos de calle 2023+</h2>';
  if (!f.hay_datos) h += '<p class="small">Sin capa de fotos para esta vía.</p>';
  else {
    h += `<dl><dt>Cobertura de tramos con foto 2023+</dt><dd>${fmt(f.cobertura_pct)} % (${f.tramos_con_foto ?? 0} de ${f.tramos} tramos)</dd>` +
      `<dt>Fechas de las fotos</dt><dd>${esc(f.fecha_min || '—')} a ${esc(f.fecha_max || '—')}</dd>` +
      `<dt>Ancho mediano, fotos 2023+</dt><dd>${fmt(f.ancho_mediano_fotos_m)} m</dd>` +
      `<dt>Ancho mediano, imagen 2010</dt><dd>${fmt(f.ancho_mediano_2010_m)} m</dd>` +
      `<dt>Diferencia mediana (fotos − 2010)</dt><dd>${f.dif_mediana_pct == null ? '—' : signo(f.dif_mediana_pct) + ' %'}</dd></dl>`;
  }
  h += '<h2 style="margin-top:12px">Advertencias</h2>' + (r.advertencias || []).map((a) => `<p class="warn">${esc(a)}</p>`).join('');
  const q = new URLSearchParams({via: r.via});
  h += `<div class="btns" style="margin-top:10px"><a class="btn" id="expKml" download href="/api/mapa/via/exportar?${q}&formato=kml">Descargar KML</a>` +
    `<a class="btn" id="expCsv" download href="/api/mapa/via/exportar?${q}&formato=csv">Descargar CSV</a></div>` +
    '<p class="small">El KML se abre en Google Earth (solo como visor).</p>';
  el.innerHTML = h;
}

// --- Carga de una vía ---
// Motor por defecto: la versión vN más alta (v3, v4…), luego «nuevo», luego «anterior».
const preferido = (ms) => [...ms].filter((m) => /^v\d+$/.test(m)).sort((a, b) => b.slice(1) - a.slice(1))[0] ||
  ['nuevo', 'anterior'].find((m) => ms.includes(m)) || ms[0];

async function pedir(nombre, motor, calcular) {
  const q = new URLSearchParams({nombre}); if (motor) q.set('motor', motor); if (calcular) q.set('calcular', 'true');
  try { return await get('/api/mapa/resultado?' + q); } catch (e) {
    throw new Error(e.message === '404' ? 'Sin resultado guardado de esa vialidad y motor' : e.message);
  }
}
const opcional = (url) => get(url).catch(() => null);

async function cargar(calcular = false) {
  const nombre = $('via').value.trim(); if (!nombre) return setStatus('Escriba una vialidad', 'err');
  const id = ++cargaId;
  setStatus(calcular ? 'Calculando…' : 'Cargando…', 'load');
  datos = {A: null, B: null}; mly = cob = resumen = s2 = rec = null; diagVacio();
  let err = '';
  const q = new URLSearchParams({via: nombre});
  const [rm, rc, rr] = [
    opcional('/api/mapa/mapillary?' + new URLSearchParams({via: nombre, metodo: $('mlyMetodo').value})),
    opcional('/api/mapa/mapillary/cobertura?' + q),
    opcional('/api/mapa/via/resumen?' + new URLSearchParams({via: nombre, motor: $('motorA').value || ''})),
  ];
  const rs2 = opcional('/api/mapa/sentinel2?' + q);
  const rrec = opcional('/api/mapa/reciente?' + q);
  try {
    datos.A = await pedir(nombre, $('motorA').value, calcular);
    datos.B = $('motorB').value ? await pedir(nombre, $('motorB').value, false) : null;
  } catch (e) { err = e.message; }
  [mly, cob, resumen, s2, rec] = await Promise.all([rm, rc, rr, rs2, rrec]);
  if (id !== cargaId) return;  // otra vía se eligió mientras tanto
  $('mlyInfo').textContent = mly?.features.length ? `${mly.features.length} tramos de 50 m` : (cob ? `${cob.features.length} tramos con cobertura` : 'Sin fotos de calle para esta vía');
  $('s2Info').textContent = s2 ? `${s2.features.length} tramos de 50 m (${s2.fecha_antes?.fecha} → ${s2.fecha_despues?.fecha})` : 'Sin capa Sentinel-2 para esta vía';
  $('recInfo').textContent = rec ? `${rec.features.length} trozos; intervalo ${Math.round(rec.features.reduce((a, f) => a + (f.properties.area_min_m2 || 0), 0))}–${Math.round(rec.features.reduce((a, f) => a + (f.properties.area_max_m2 || 0), 0))} m²` : 'Sin estimado reciente para esta vía';
  render(); dibujarS2(); dibujarRec(); ajustar();
  if (err && !mly && !cob) setStatus(err, 'err');
  else setStatus(err ? err + ' (se muestran las fotos de calle)' : 'Listo', err ? 'err' : 'ok');
  if (history.replaceState) history.replaceState(null, '', '?via=' + encodeURIComponent(nombre));
}

function elegirVia(nombre, motor) {
  $('via').value = nombre; cerrarSug();
  const v = vias.find((x) => norm(x.nombre) === norm(nombre));
  const ms = v?.motores || [];
  if (ms.length && !ms.includes($('motorA').value)) $('motorA').value = preferido(ms);
  if (!ms.length) $('motorA').value = $('motorA').options[0]?.value || '';
  if (motor && [...$('motorA').options].some((o) => o.value === motor)) $('motorA').value = motor;
  $('motorB').value = '';
  mostrar('via');
  return cargar();
}

// --- Buscador con autocompletado ---
let sugItems = [], sugIdx = -1;
function cerrarSug() { $('sug').hidden = true; $('via').setAttribute('aria-expanded', 'false'); sugIdx = -1; }
function marcarSug() {
  [...$('sug').children].forEach((li, i) => { li.setAttribute('aria-selected', i === sugIdx ? 'true' : 'false'); if (i === sugIdx) li.scrollIntoView({block: 'nearest'}); });
}
function mostrarSug() {
  const q = norm($('via').value);
  sugItems = vias.filter((v) => !q || norm(v.nombre).includes(q))
    .sort((a, b) => (norm(b.nombre).startsWith(q) - norm(a.nombre).startsWith(q)) || (b.prioritaria - a.prioritaria));
  $('sug').innerHTML = sugItems.map((v, i) => `<li role="option" id="sug${i}" data-i="${i}" aria-selected="false"><span>${esc(v.nombre)}</span>` +
    `<small>${v.motores.length ? '2010' : ''}${v.motores.length && (v.fotos.length || v.cobertura) ? ' · ' : ''}${v.fotos.length || v.cobertura ? 'fotos 2023+' : ''}${!v.motores.length && !v.fotos.length && !v.cobertura ? 'sin datos aún' : ''}</small></li>`).join('') ||
    '<li role="option" aria-selected="false"><span>Sin coincidencias (Enter intenta con ese nombre)</span></li>';
  $('sug').hidden = false; $('via').setAttribute('aria-expanded', 'true'); sugIdx = -1;
}
$('via').addEventListener('input', mostrarSug);
$('via').addEventListener('focus', mostrarSug);
$('via').addEventListener('keydown', (e) => {
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault(); if ($('sug').hidden) mostrarSug();
    sugIdx = Math.max(-1, Math.min(sugItems.length - 1, sugIdx + (e.key === 'ArrowDown' ? 1 : -1))); marcarSug();
  } else if (e.key === 'Enter') {
    e.preventDefault();
    const v = sugItems[sugIdx] || sugItems.find((x) => norm(x.nombre) === norm($('via').value)) || sugItems[0];
    elegirVia(v && sugItems.length ? v.nombre : $('via').value.trim());
  } else if (e.key === 'Escape') cerrarSug();
});
$('sug').addEventListener('mousedown', (e) => {
  const li = e.target.closest('li[data-i]'); if (!li) return;
  e.preventDefault(); elegirVia(sugItems[+li.dataset.i].nombre);
});
document.addEventListener('click', (e) => { if (!e.target.closest('#barra')) cerrarSug(); });

// --- Vistas Vía / Ciudad ---
function mostrar(v) {
  $('vista-via').hidden = v !== 'via'; $('ciudad').hidden = v !== 'ciudad';
  $('tabVia').setAttribute('aria-pressed', v === 'via'); $('tabCiudad').setAttribute('aria-pressed', v === 'ciudad');
  $('barra').hidden = v !== 'via';
  if (v === 'via') setTimeout(() => Object.values(mapas).forEach((m) => m.invalidateSize()), 0);
  if (v === 'ciudad' && mapC) setTimeout(() => { mapC.invalidateSize(); cargarTeselas(); }, 0);
}
$('tabVia').onclick = () => mostrar('via');
$('tabCiudad').onclick = () => abrirCiudad();

let ciudad = null, orden = {col: null, asc: true};
const colVia = () => ['via', 'vialidad', 'nombre'].find((c) => ciudad.columnas.includes(c)) || ciudad.columnas[0];
const num = (s) => { const n = parseFloat(String(s ?? '').replace(/,/g, '')); return isNaN(n) || !/^\s*-?[\d.,]+\s*%?\s*$/.test(String(s)) ? null : n; };
async function cargarCiudad() {
  try { ciudad = await get('/api/mapa/ciudad'); } catch (e) { $('ciudadFuente').textContent = 'No se pudo cargar la tabla'; return; }
  $('ciudadFuente').textContent = 'Fuente: ' + ciudad.fuente + ` · ${ciudad.filas.length} vías`;
  pintarCiudad();
}
function pintarCiudad() {
  if (!ciudad) return;
  const q = norm($('ciudadFiltro').value), cv = colVia();
  let filas = ciudad.filas.filter((f) => !q || norm(f[cv]).includes(q));
  if (orden.col) {
    const todasNum = filas.every((f) => f[orden.col] === '' || f[orden.col] == null || num(f[orden.col]) != null);
    const k = (f) => todasNum ? (num(f[orden.col]) ?? -Infinity) : norm(f[orden.col]);
    filas = [...filas].sort((a, b) => (k(a) < k(b) ? -1 : k(a) > k(b) ? 1 : 0) * (orden.asc ? 1 : -1));
  }
  const cab = ciudad.columnas.map((c) => `<th scope="col" data-c="${esc(c)}" tabindex="0" aria-sort="${orden.col === c ? (orden.asc ? 'ascending' : 'descending') : 'none'}">${esc(c.replace(/_/g, ' '))}</th>`).join('');
  const cuerpo = filas.map((f) => '<tr>' + ciudad.columnas.map((c) => {
    if (c === cv) return `<td><a href="?via=${encodeURIComponent(f[c])}" data-via="${esc(f[c])}">${esc(f[c])}</a></td>`;
    const n = num(f[c]);
    return `<td title="${esc(f[c])}">${n != null && !/%/.test(f[c]) ? fmt(n) : esc(f[c])}</td>`;
  }).join('') + '</tr>').join('');
  $('ciudadTabla').innerHTML = `<thead><tr>${cab}</tr></thead><tbody>${cuerpo}</tbody>`;
}
$('ciudadFiltro').oninput = pintarCiudad;
$('ciudadTabla').addEventListener('click', (e) => {
  const a = e.target.closest('a[data-via]');
  if (a) { e.preventDefault(); elegirVia(a.dataset.via); return; }
  const th = e.target.closest('th[data-c]'); if (!th) return;
  orden = {col: th.dataset.c, asc: orden.col === th.dataset.c ? !orden.asc : true}; pintarCiudad();
});
$('ciudadTabla').addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.matches('th[data-c]')) e.target.click(); });

// --- Ciudad completa: teselas GeoJSON precomputadas (scripts/capa_ciudad.py), sin plugins ---
const nivelPara = (z) => (z >= 16 ? 16 : z >= 14 ? 14 : 12);  // niveles de tesela publicados: 12, 14, 16
const ORDEN_C = ['excluido', 'reciente', 'estimado', 'incierto', 'inferido', 'medido'];  // dibujo: medido encima
const CATS_C = [...CATS.slice(0, 4), ['reciente', 'Estimado reciente (post-2010, no es medición)', '#d95f02'], CATS[4]];
const COLOR_C = Object.fromEntries(CATS_C.map((c) => [c[0], c[2]]));
const visibleC = Object.fromEntries(CATS_C.map((c) => [c[0], c[0] !== 'excluido']));
const MAX_TESELAS = 30;
let mapC = null, rendC = null, capaC = {nivel: null, tiles: new Map()}, tCarga = 0;

function iniciarMapaCiudad() {
  if (mapC) return mapC.invalidateSize();
  rendC = L.canvas({padding: .3, tolerance: 8});
  mapC = L.map('mapC', {preferCanvas: true, renderer: rendC, zoomControl: true, zoomSnap: 1}).setView([29.0892, -110.9613], 12);
  const cartoC = L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', {maxZoom: 19, subdomains: 'abcd', attribution: ATRIB}).addTo(mapC);
  controlImagenes(mapC, cartoC);
  mapC.on('click', clicCiudad);
  mapC.on('moveend', () => { clearTimeout(tCarga); tCarga = setTimeout(cargarTeselas, 150); });
  cargarTeselas();
}
// Capa «Ancho actual (fotos 2023+)» de la ciudad (scripts/mapillary_ciudad_medir.py): misma simbología y popup que la de una vía.
let anchoCiudad = null, anchoCiudadCarga = null;
async function alternarAnchoCiudad() {
  if (anchoCiudad) { mapC.removeLayer(anchoCiudad); anchoCiudad = null; }
  $('ciudadAnchoLeyenda').innerHTML = '';
  if (!$('ciudadAnchoChk').checked) return;
  anchoCiudadCarga ||= opcional('/api/mapa/mapillary/ciudad');
  const fc = await anchoCiudadCarga;
  if (!$('ciudadAnchoChk').checked || anchoCiudad) return;
  if (!fc?.features?.length) { $('ciudadAnchoInfo').textContent = 'Sin tramos calculados todavía (scripts/mapillary_ciudad_medir.py).'; return; }
  anchoCiudad = L.geoJSON(fc, {
    filter: (f) => f.properties.ancho_m != null,
    renderer: rendC,
    style: (f) => ({color: colorAncho(f.properties.ancho_m), weight: 5, opacity: .25 + .75 * Math.min(1, Math.max(0, f.properties.confianza ?? .5)), lineCap: 'butt'}),
    onEachFeature: (f, l) => l.bindPopup(popupMly(f.properties) + `<br><small>${esc(f.properties.grupo || '')} · ${esc(f.properties.sesgo_conocido || '')}</small>`),
  }).addTo(mapC);
  $('ciudadAnchoLeyenda').innerHTML = '<b>Ancho (m)</b> · opacidad = confianza · +21 % vs 2010 (n=12) · ' + RANGOS.map((r) => `<span class="sw" style="background:${r[2]}"></span>${r[0]}–${r[1] === 99 ? '+' : r[1]} `).join('');
}
$('ciudadAnchoChk').onchange = alternarAnchoCiudad;
const tileXY = (lat, lng, z) => {
  const n = 2 ** z, r = lat * Math.PI / 180;
  return [Math.min(n - 1, Math.max(0, Math.floor((lng + 180) / 360 * n))), Math.min(n - 1, Math.max(0, Math.floor((1 - Math.asinh(Math.tan(r)) / Math.PI) / 2 * n)))];
};
function limpiarCapaC() { capaC.tiles.forEach((t) => { t.ctrl?.abort(); t.capa && mapC.removeLayer(t.capa); }); capaC = {nivel: capaC.nivel, tiles: new Map()}; }
function estiloC(f) {
  const c = f.properties.c, col = c === 'reciente' ? ({mapillary: '#d95f02', sentinel2_desmezcla: '#1b9e77'}[f.properties.f] || '#d95f02') : COLOR_C[c];
  const hl = viaBuscada && f.properties.k === viaBuscada;
  if (hl) return {color: '#000', weight: 3, fillColor: col, fillOpacity: .85};
  return {color: col, weight: c === 'excluido' ? .6 : 1, fillColor: col, fillOpacity: c === 'excluido' ? .3 : c === 'reciente' ? .4 : .7, dashArray: c === 'reciente' ? '3 3' : null};
}
// Clic: una sola prueba de impacto sobre TODAS las features cargadas (no la capa canvas superior).
// Gana la vía buscada si está dentro de la tolerancia; si no, la más cercana (medido antes que el resto).
let viaBuscada = null;
const TOL_PX = 10;
function distSeg(p, a, b) {
  const dx = b[0] - a[0], dy = b[1] - a[1], l = dx * dx + dy * dy;
  const t = l ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l)) : 0;
  return Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy);
}
function distAnillo(p, r, pr) {  // [distancia al borde, dentro (par-impar)]
  let d = Infinity, dentro = false, q0 = pr(r[0]);
  for (let i = 1; i < r.length; i++) {
    const q1 = pr(r[i]); d = Math.min(d, distSeg(p, q0, q1));
    if ((q0[1] > p[1]) !== (q1[1] > p[1]) && p[0] < (q1[0] - q0[0]) * (p[1] - q0[1]) / (q1[1] - q0[1]) + q0[0]) dentro = !dentro;
    q0 = q1;
  }
  return [d, dentro];
}
function distFeature(p, g, pr) {
  const polis = g.type === 'Polygon' ? [g.coordinates] : g.type === 'MultiPolygon' ? g.coordinates : [];
  let best = Infinity;
  for (const poli of polis) {
    let dentro = false, d = Infinity;
    for (const r of poli) { const [dr, di] = distAnillo(p, r, pr); d = Math.min(d, dr); if (di) dentro = !dentro; }
    best = Math.min(best, dentro ? 0 : d);
  }
  return best;
}
function tramoEn(latlng) {
  const z = mapC.getZoom(), pr = (c) => { const q = mapC.project(L.latLng(c[1], c[0]), z); return [q.x, q.y]; };
  const p = mapC.project(latlng, z); const pp = [p.x, p.y], c = [];
  capaC.tiles.forEach((t) => (t.data?.features || []).forEach((f) => {
    if (visibleC[f.properties.c] === false) return;
    const d = distFeature(pp, f.geometry, pr);
    if (d <= TOL_PX) c.push({f, d, rango: f.properties.c === 'excluido' ? 9 : ORDEN_C.length - 1 - ORDEN_C.indexOf(f.properties.c)});
  }));
  if (!c.length) return null;
  c.sort((a, b) => ((viaBuscada && b.f.properties.k === viaBuscada) - (viaBuscada && a.f.properties.k === viaBuscada)) || (a.rango === 9) - (b.rango === 9) || a.d - b.d || a.rango - b.rango);
  return c[0].f;
}
function clicCiudad(e) {
  const f = tramoEn(e.latlng); if (!f) return;
  const p = f.properties, k = String(p.k || '');
  if (k.startsWith('v7/')) { elegirVia(p.n, 'v7'); return; }
  const sin = k.startsWith('sn/');
  L.popup().setLatLng(e.latlng).setContent(`<b>${esc(p.n)}</b><br><span class="sw" style="background:${COLOR_C[p.c] || '#999'}"></span>${esc(p.c)}` +
    `<br><span class="small">${sin ? 'Vía sin nombre en OSM: sin vista de detalle.' : k.startsWith('rec/') ? 'Estimado reciente (no es medición).' : 'Zona excluida.'}</span>`).openOn(mapC);
}
function repintarC() { capaC.tiles.forEach((t) => t.data && pintarTesela(t, t.data)); }
function buscada(k, bb) {
  viaBuscada = k || null; repintarC();
  if (bb && bb.length === 4 && !bb.some(isNaN)) mapC.fitBounds([[bb[1], bb[0]], [bb[3], bb[2]]], {maxZoom: 16, padding: [20, 20]});
}
function pintarTesela(t, data) {
  const fs = (data.features || []).filter((f) => visibleC[f.properties.c] !== false)
    .sort((a, b) => ORDEN_C.indexOf(a.properties.c) - ORDEN_C.indexOf(b.properties.c));
  if (t.capa) mapC.removeLayer(t.capa);
  t.capa = L.geoJSON({type: 'FeatureCollection', features: fs}, {renderer: rendC, style: estiloC, interactive: false}).addTo(mapC);
}
async function cargarTeselas() {
  if (!mapC || $('ciudad').hidden) return;
  const z = nivelPara(mapC.getZoom()), b = mapC.getBounds();
  if (capaC.nivel !== z) { limpiarCapaC(); capaC.nivel = z; }
  const [x0, y0] = tileXY(b.getNorth(), b.getWest(), z), [x1, y1] = tileXY(b.getSouth(), b.getEast(), z);
  const quiero = new Set();
  for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) quiero.add(`${x}/${y}`);
  $('ciudadEstado').textContent = quiero.size > MAX_TESELAS ? 'Acerque el mapa para ver el detalle.' : '';
  capaC.tiles.forEach((t, k) => { if (!quiero.has(k)) { t.ctrl?.abort(); t.capa && mapC.removeLayer(t.capa); capaC.tiles.delete(k); } });
  if (quiero.size > MAX_TESELAS) return;
  const nivel = capaC.nivel;
  await Promise.all([...quiero].filter((k) => !capaC.tiles.has(k)).map(async (k) => {
    const t = {ctrl: new AbortController(), capa: null, data: null}; capaC.tiles.set(k, t);
    try {
      const r = await fetch(`/api/mapa/ciudad/teselas/${nivel}/${k}.geojson`, {signal: t.ctrl.signal});
      if (!r.ok) throw new Error(r.status);
      t.data = await r.json(); t.ctrl = null;
      if (capaC.nivel === nivel && capaC.tiles.get(k) === t) pintarTesela(t, t.data);
    } catch (e) { if (e.name !== 'AbortError') { capaC.tiles.delete(k); $('ciudadEstado').textContent = 'No se pudieron cargar algunas teselas'; } }
  }));
}
function leyendaCiudad() {
  $('ciudadLeyenda').innerHTML = '<b>Capas</b><br>' + CATS_C.map((c) => `<label><input type="checkbox" data-c="${c[0]}"${visibleC[c[0]] ? ' checked' : ''}><span class="sw" style="background:${c[2]}"></span>${esc(c[1])}</label>`).join('') +
    '<p class="small">Toque un tramo para abrir esa vía en la vista Vía. Con zoom bajo la geometría está simplificada.</p>';
}
$('ciudadLeyenda').addEventListener('change', (e) => {
  const c = e.target.dataset.c; if (!c) return;
  visibleC[c] = e.target.checked; repintarC();
});
async function tablaRango() {
  let r; try { r = await get('/api/mapa/rango'); } catch (e) { $('ciudadRango').innerHTML = '<h2>Rango oficial de las 51 vías prioritarias</h2><p class="small">No disponible.</p>'; return; }
  const t = r.total || {};
  $('ciudadRango').innerHTML = `<h2>Rango oficial de las ${r.filas.length} vías prioritarias (m²)</h2>` +
    `<p class="small"><b>Total: ${fmt(t.inferior_m2)} – ${fmt(t.superior_m2)}</b> (inferior ${esc(((r.filas || [])[0] || {}).motor_inferior || 'v8')} – superior v5; suma por vía, con doble conteo en cruces) + incierto aparte ${fmt(t.incierto_m2)}. Sin validación independiente &lt; 5 %.</p>` +
    '<div class="tablewrap"><table><thead><tr><th scope="col">Vía</th><th scope="col">Inferior (v7)</th><th scope="col">Superior (v5)</th><th scope="col">Ampl. %</th><th scope="col">Incierto (aparte)</th><th scope="col">Causas del incierto</th></tr></thead><tbody>' +
    r.filas.map((f) => `<tr><td><a href="#" data-via="${esc(f.via)}">${esc(f.via)}</a></td><td>${fmt(f.inferior_m2)}</td><td>${fmt(f.superior_m2)}</td><td>${fmt(f.amplitud_pct)}</td><td>${fmt(f.incierto_m2)}</td>` +
      `<td class="small">${f.causas_incierto ? f.causas_incierto.slice(0, 3).map((c) => `${esc(c[0].replace(/_/g, ' '))} ${fmt(c[1])}`).join(' · ') : 'sin desglose'}</td></tr>`).join('') + '</tbody></table></div>';
}
$('ciudadRango').addEventListener('click', (e) => { const a = e.target.closest('a[data-via]'); if (!a) return; e.preventDefault(); elegirVia(a.dataset.via, null); });
async function totalesCiudad() {
  let r; try { r = await get('/api/mapa/ciudad/resumen'); } catch (e) { $('ciudadTotales').innerHTML = '<h2>Totales de la ciudad</h2><p class="small">Resumen no disponible.</p>'; return; }
  const m2 = r.m2_por_categoria || {}, rec = r.estimado_reciente_m2, cob = r.cobertura_red_pct;
  const kr = r.km_red, kf = r.km_por_fuente || {}, km = r.km_medidos, kmf = r.km_medidos_por_fuente || {};
  const pc = (v) => kr ? Math.min(100, 100 * (v || 0) / kr) : 0, f1 = (v) => (v == null ? '—' : fmt(v));
  const seg = [['con nombre', kf.con_nombre, kmf.con_nombre, '#1b6ca8'], ['sin nombre', kf.sin_nombre, kmf.sin_nombre, '#6a51a3']];
  const barra = kr ? `<div class="cob" role="img" aria-label="Cobertura de la red: ${f1(km)} km medidos de ${f1(kr)} km"><div class="cobbar">` +
    seg.map((x) => `<i style="width:${pc(x[1]).toFixed(2)}%;background:${x[3]}" title="${x[0]}: ${f1(x[1])} km con resultado"></i>`).join('') + '</div>' +
    `<p class="small"><b>${f1(km)} km medidos de ${f1(kr)} km de red${km != null ? ` (${(100 * km / kr).toFixed(1)} %)` : ''}.</b> Con resultado: ` +
    seg.map((x) => `<span class="sw" style="background:${x[3]}"></span>${x[0]} ${f1(x[1])} km (${pc(x[1]).toFixed(1)} %; medidos ${f1(x[2])} km)`).join(' · ') +
    ` · <span class="sw" style="background:#d95f02"></span>estimado reciente ${Array.isArray(rec) ? `${fmt(rec[0])}–${fmt(rec[1])} m²` : '—'} (sin km: no es medición)</p></div>` : '<p class="small">Cobertura de red no disponible.</p>';
  const caja = (t, v) => `<div>${t}<b>${v}</b></div>`;
  $('ciudadTotales').innerHTML = '<h2>Totales de la ciudad</h2>' + barra + '<div class="tot">' +
    CATS.map((c) => caja(`<span class="sw" style="background:${c[2]}"></span>${esc(c[0])} (m²)`, fmt(m2[c[0]]))).join('') +
    caja('Estimado reciente (m², rango)', Array.isArray(rec) ? `${fmt(rec[0])}–${fmt(rec[1])}` : '—') +
    caja('km medidos', fmt(r.km_medidos)) + caja('Cobertura de la red', cob == null ? '—' : fmt(cob) + ' %') + caja('Red total (km)', fmt(r.km_red)) +
    caja('Vías con nombre', fmt(r.vias_con_nombre)) + caja('Vías sin nombre', fmt(r.vias_sin_nombre)) + '</div>' +
    `<p class="small">${esc(r.fuente || '')}${r.generado ? ' · ' + esc(r.generado) : ''}${r.respaldo ? ' · agregado de respaldo' : ''}. ${esc(r.nota || '')} Sin validación independiente &lt; 5 %: no es precisión verificada.</p>`;
}
let tBusca = 0;
$('ciudadBuscar').oninput = () => {
  clearTimeout(tBusca); const q = $('ciudadBuscar').value.trim(), ul = $('ciudadRes');
  if (q.length < 2) { ul.hidden = true; return; }
  tBusca = setTimeout(async () => {
    let r; try { r = await get('/api/mapa/ciudad/buscar?' + new URLSearchParams({q})); } catch (e) { return; }
    ul.innerHTML = r.resultados.length ? r.resultados.map((x) => `<li><span>${esc(x.nombre)} <span class="small">${x.tipo === 'v7' ? '' : x.tipo === 'sn' ? '(sin nombre)' : '(estimado reciente)'}</span></span>` +
      `<span><button data-k="${esc(x.k)}" data-bb="${esc((x.bbox || []).join(','))}">Ver</button>${x.abrible ? ` <button data-k="${esc(x.k)}" data-via="${esc(x.nombre)}">Abrir</button>` : ''}</span></li>`).join('') +
      (r.total > r.resultados.length ? `<li class="small">${r.total} coincidencias; afine la búsqueda</li>` : '') : '<li class="small">Sin coincidencias</li>';
    ul.hidden = false;
  }, 200);
};
$('ciudadRes').addEventListener('click', (e) => {
  const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.via) { viaBuscada = b.dataset.k; elegirVia(b.dataset.via, 'v7'); return; }
  const bb = b.dataset.bb.split(',').map(Number); if (bb.length !== 4 || bb.some(isNaN)) return;
  buscada(b.dataset.k, bb); $('mapC').scrollIntoView({block: 'nearest'});
});
let ciudadIniciada = false;
function abrirCiudad() {
  mostrar('ciudad'); iniciarMapaCiudad();
  if (!ciudadIniciada) { ciudadIniciada = true; cargarCiudad(); leyendaCiudad(); tablaRango(); totalesCiudad(); }
}

// --- Controles ---
$('cargar').onclick = () => cargar(false);
$('calcular').onclick = () => cargar(true);
$('modo').onchange = () => datos.A && render();
$('motorA').onchange = $('motorB').onchange = () => $('via').value && cargar();
$('mlyAncho').onchange = $('mlyCob').onchange = () => { dibujarMly(); };
$('s2Cambio').onchange = dibujarS2;
$('recCapa').onchange = dibujarRec;
$('mlyMetodo').onchange = async () => {
  const via = $('via').value.trim(); if (!via) return;
  mly = await opcional('/api/mapa/mapillary?' + new URLSearchParams({via, metodo: $('mlyMetodo').value}));
  $('mlyInfo').textContent = mly?.features.length ? `${mly.features.length} tramos de 50 m` : 'Sin datos para ese método';
  dibujarMly();
};

async function iniciar() {
  let info = {motor_vigente: '', vias: []}, mot = {vialidades: []};
  try { [info, mot] = await Promise.all([get('/api/mapa/vias'), get('/api/mapa/vialidades')]); } catch (e) { setStatus('API no disponible', 'err'); }
  vias = info.vias;
  const motores = [...new Set([info.motor_vigente, ...mot.vialidades.flatMap((v) => v.motores)].filter(Boolean))];
  const opt = (m) => `<option value="${esc(m)}">${esc(m)}${m === info.motor_vigente ? ' (vigente)' : ''}</option>`;
  $('motorA').innerHTML = motores.map(opt).join('');
  $('motorB').innerHTML = '<option value="">— ninguno —</option>' + motores.map(opt).join('');
  avisoFecha();
  const sel = new URLSearchParams(location.search);
  if (sel.get('mly')) { $('mlyAncho').checked = sel.get('mly') !== 'cob'; $('mlyCob').checked = sel.get('mly') !== 'ancho'; }
  const v0 = sel.get('via');
  if (location.hash === '#ciudad') abrirCiudad();
  if (v0) {
    $('via').value = v0;
    const m0 = vias.find((v) => norm(v.nombre) === norm(v0))?.motores || [];
    if (sel.get('a') || m0.length) $('motorA').value = sel.get('a') || preferido(m0);
    if (sel.get('b')) $('motorB').value = sel.get('b');
    await cargar();
  }
}
iniciar();
