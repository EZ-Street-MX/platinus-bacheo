'use strict';
// Mapa de diagnóstico: categorías por color, panel de causa e comparación de motores. Contrato: docs/contrato-diagnostico.md
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = (n) => (n == null || isNaN(n)) ? '—' : Number(n).toLocaleString('es-MX', {maximumFractionDigits: 1});
const CATS = [
  ['medido', 'Medido (asfalto observado)', '#2e9e4f'], ['inferido', 'Inferido con evidencia', '#f2c230'],
  ['estimado', 'Estimado (no es medición)', '#f08a24'], ['incierto', 'Incierto', '#8a8f98'],
  ['excluido', 'Rechazado / ajeno (excluido)', '#d63a3a'],
];
const COLOR = Object.fromEntries(CATS.map((c) => [c[0], c[2]]));
const ATRIB = '&copy; Colaboradores de <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions">CARTO</a>';
const mapas = {};
let datos = {A: null, B: null};

function setStatus(m, cls = '') { const s = $('status'); s.className = cls; s.textContent = m; }

function crearMapa(el) {
  const m = L.map(el, {zoomControl: true}).setView([29.0892, -110.9613], 13);
  // CARTO Voyager (datos OSM, uso libre con atribución); sin Google/Bing/Mapbox/Esri.
  L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', {maxZoom: 20, subdomains: 'abcd', attribution: ATRIB}).addTo(m);
  m.grupo = L.layerGroup().addTo(m);
  return m;
}
mapas.A = crearMapa('mapA');

function sincronizar(a, b) {
  let lock = false;
  const seguir = (o, d) => o.on('move', () => { if (lock) return; lock = true; d.setView(o.getCenter(), o.getZoom(), {animate: false}); lock = false; });
  seguir(a, b); seguir(b, a);
}

// Propiedades de un polígono = metadatos de la categoría + las propias de la geometría (contrato de diagnóstico).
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

function leyenda() {
  const va = datos.A?.vialidades?.[0], vb = datos.B?.vialidades?.[0];
  const m2 = (v, c) => v?.m2_por_categoria?.[c];
  let h = `<h2>Leyenda y m²</h2><table><tr><th>Categoría</th><th>A</th>${vb ? '<th>B</th><th>B−A</th>' : ''}</tr>`;
  for (const [c, t, col] of CATS) {
    if (c === 'excluido' && m2(va, c) == null && !vb) { h += `<tr><td><span class="sw" style="background:${col}"></span>${t}</td><td>no cuenta</td></tr>`; continue; }
    h += `<tr><td><span class="sw" style="background:${col}"></span>${t}</td><td>${fmt(m2(va, c))}</td>` +
      (vb ? `<td>${fmt(m2(vb, c))}</td><td>${m2(va, c) != null && m2(vb, c) != null ? fmt(m2(vb, c) - m2(va, c)) : '—'}</td>` : '') + '</tr>';
  }
  $('leyenda').innerHTML = h + '</table>' + (va?.advertencias || []).map((a) => `<p class="warn">${esc(a)}</p>`).join('');
}

function render() {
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
  const caja = mapas.A.grupo.getLayers().map((l) => l.getBounds?.()).filter((b) => b && b.isValid());
  if (caja.length) mapas.A.fitBounds(caja.reduce((a, b) => a.extend(b)), {padding: [30, 30], maxZoom: 19});
  leyenda();
}

async function pedir(nombre, motor, calcular) {
  const q = new URLSearchParams({nombre}); if (motor) q.set('motor', motor); if (calcular) q.set('calcular', 'true');
  const r = await fetch('/api/mapa/resultado?' + q);
  if (!r.ok) throw new Error(r.status === 404 ? 'Sin resultado guardado para esa vialidad y motor' : 'Error ' + r.status);
  return r.json();
}

async function cargar(calcular = false) {
  const nombre = $('via').value.trim(); if (!nombre) return setStatus('Escriba una vialidad', 'err');
  setStatus(calcular ? 'Calculando…' : 'Cargando…', 'load');
  try {
    datos.A = await pedir(nombre, $('motorA').value, calcular);
    datos.B = $('motorB').value ? await pedir(nombre, $('motorB').value, false) : null;
    render(); setStatus('Listo', 'ok'); $('diag').innerHTML = '<h2>Diagnóstico</h2><p class="small">Haga clic en un polígono del mapa.</p>';
  } catch (e) { setStatus(e.message, 'err'); }
}

async function iniciar() {
  let info = {motor_vigente: '', vialidades: []};
  try { info = await (await fetch('/api/mapa/vialidades')).json(); } catch (e) { setStatus('API no disponible', 'err'); }
  $('vias').innerHTML = info.vialidades.map((v) => `<option value="${esc(v.nombre)}">`).join('');
  const motores = [...new Set([info.motor_vigente, ...info.vialidades.flatMap((v) => v.motores)].filter(Boolean))];
  const opt = (m) => `<option value="${esc(m)}">${esc(m)}${m === info.motor_vigente ? ' (vigente)' : ''}</option>`;
  $('motorA').innerHTML = motores.map(opt).join('');
  $('motorB').innerHTML = '<option value="">— ninguno —</option>' + motores.map(opt).join('');
  const sel = new URLSearchParams(location.search);
  const v0 = sel.get('via') || info.vialidades[0]?.nombre || '';
  $('via').value = v0;
  const m0 = info.vialidades.find((v) => v.nombre === v0)?.motores || [];
  if (sel.get('a') || m0.length) $('motorA').value = sel.get('a') || m0[0];
  if (sel.get('b')) $('motorB').value = sel.get('b');
  else if (m0.length > 1) $('motorB').value = m0[m0.length - 1];
  if (v0 && m0.length) cargar();
}
$('cargar').onclick = () => cargar(false);
$('calcular').onclick = () => cargar(true);
$('modo').onchange = () => datos.A && render();
$('motorB').onchange = () => $('via').value && cargar();
iniciar();
