'use strict';
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = (n, d = 1) => (n == null || isNaN(n)) ? '—' : Number(n).toLocaleString('es-MX', {minimumFractionDigits: d, maximumFractionDigits: d});
const KEY = 'platinus:proyecto';

const state = {params: null, result: null, auto: null, overrides: {}, history: [], medicion: null, modo: "estimacion"};
let segLayers = {}, selId = null;

// ---------- Mapa ----------
const map = L.map('map', {zoomControl: true}).setView([29.0892, -110.9613], 12);
// Base cartográfica: CARTO Voyager (datos OSM, uso libre con atribución); tile.openstreetmap.org bloquea apps (403).
const carto = L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', {
  maxZoom: 20, subdomains: 'abcd',
  attribution: '&copy; Colaboradores de <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions">CARTO</a>',
});
const sat = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {maxZoom: 19, attribution: 'Imágenes &copy; Esri, Maxar, Earthstar Geographics y la comunidad de usuarios de GIS'});
carto.addTo(map);
L.control.layers({'Cartográfico': carto, 'Satelital': sat}, null, {position: 'topright'}).addTo(map);
L.control.scale({imperial: false}).addTo(map);
const gNeta = L.layerGroup().addTo(map), gSeg = L.layerGroup().addTo(map), gMk = L.layerGroup().addTo(map);

const clasesMedicion = {
  asfalto: ['Asfalto', '#1454a3'],
  concreto: ['Concreto', '#6b7280'],
  camellon: ['Camellón', '#247c41'],
  vegetacion: ['Vegetación', '#548c31'],
  banqueta: ['Banqueta / peatonal', '#bd8602'],
  desconocido: ['Desconocido', '#633e79'],
  otro: ['Otro', '#a75b3b'],
  directo: ['Asfalto directo', '#16713a'],
  inferido: ['Asfalto inferido', '#aa7400'],
  excluido: ['Excluido', '#b42318'],
  incierto: ['Incierto', '#5f6877'],
  bordes: ['Bordes de calzada', '#163e62'],
};
const clasesContextuales = new Set(['directo', 'inferido', 'excluido', 'incierto', 'bordes']);
const tiposInferencia = {por_sombra: 'Sombra', por_vehiculo: 'Vehículo',
  por_follaje: 'Follaje', por_multitemporal: 'Multitemporal'};
const medicionContextual = v => Number.isFinite(v.asfalto_total_m2) || Number.isFinite(v.asfalto_directo_m2);
function inferencia(v) {
  const fuente = v.desglose_inferido_m2 || v.asfalto_inferido_desglose_m2 || v.desglose_inferido || {};
  return Object.entries(tiposInferencia)
    .map(([k, label]) => [label, v[k] ?? fuente[k]])
    .filter(([, valor]) => Number.isFinite(valor));
}
const gruposMedicion = Object.fromEntries(
  Object.keys(clasesMedicion).map((clase) => [clase, L.layerGroup()])
);
const paneMedicion = map.createPane('medicion');
paneMedicion.style.zIndex = '425';
const rendererMedicion = L.svg({pane: 'medicion'});
map.addLayer(rendererMedicion);
const defs = document.createElementNS('http://www.w3.org/2000/svg', 'defs');
defs.innerHTML = '<pattern id="rayado-desconocido" width="8" height="8" patternUnits="userSpaceOnUse" ' +
  'patternTransform="rotate(45)"><rect width="4" height="8" fill="#633e79" fill-opacity=".55"/></pattern>';
paneMedicion.querySelector('svg').append(defs);

function instalarLeyenda() {
  for (const [clase, [etiqueta, color]] of Object.entries(clasesMedicion)) {
    const label = document.createElement('label');
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.checked = true;
    input.id = `capa-${clase}`;
    label.dataset.capa = clase;
    input.addEventListener('change', () => alternarCapa(clase));
    const muestra = document.createElement('span');
    muestra.className = `muestra-capa muestra-${clase}`;
    muestra.style.setProperty('--color-capa', color);
    muestra.setAttribute('aria-hidden', 'true');
    label.append(input, muestra, etiqueta);
    $('leyendaMedicion').append(label);
  }
}

function alternarCapa(clase) {
  const grupo = gruposMedicion[clase];
  if (state.modo === 'medicion' && $(`capa-${clase}`).checked) grupo.addTo(map);
  else grupo.remove();
}

function drawMedicion(resultado) {
  clearEstimacion();
  const bounds = L.featureGroup();
  const conContexto = resultado.vialidades.some(medicionContextual);
  const conClasico = resultado.vialidades.some(v => !v.error && !medicionContextual(v));
  for (const label of $('leyendaMedicion').querySelectorAll('label[data-capa]')) {
    label.hidden = clasesContextuales.has(label.dataset.capa) ? !conContexto : conContexto && !conClasico;
  }
  $('leyendaBordes').hidden = !conContexto;
  Object.values(gruposMedicion).forEach((grupo) => grupo.clearLayers());
  for (const v of resultado.vialidades) {
    const contextual = medicionContextual(v);
    const bordes = v.bordes_calzada;
    if (bordes) {
      const registros = Array.isArray(bordes) ? bordes : [bordes];
      for (const b of registros) {
        const g = b.geometria || b.geometry && !b.type && b.geometry || b;
        if (!g.type) continue;
        const capa = L.geoJSON(g, {
          renderer: rendererMedicion, style: f => {
            const p = {...b.properties, ...f.properties};
            return {color: '#163e62', weight: 2,
              dashArray: p.interpolado || p.fiable === false || b.interpolado || b.fiable === false ? '5 5' : null};
          },
        }).addTo(gruposMedicion.bordes);
        bounds.addLayer(capa);
      }
    }
    for (const [clase, [, color]] of Object.entries(clasesMedicion)) {
      if (clase === 'bordes' || clasesContextuales.has(clase) !== contextual) continue;
      const geom = v.geometrias_clases?.[clase] ?? (clase === 'asfalto' ? v.geometria_asfalto : null);
      if (!geom) continue;
      const capa = L.geoJSON(geom, {renderer: rendererMedicion, style: {
        color, fillColor: color, fillOpacity: .42, weight: 1.5, className: `medicion-${clase}`,
      }});
      const detalle = clase === 'inferido' ? inferencia(v).map(([k, n]) => `${esc(k)}: ${fmt(n)} m²`) : [];
      const titulo = `${esc(clasesMedicion[clase][0])} · ${esc(v.nombre_osm || v.nombre_consultado)}`;
      capa.bindTooltip([titulo, ...detalle].join('<br>'));
      capa.addTo(gruposMedicion[clase]);
      bounds.addLayer(capa);
    }
  }
  for (const clase of Object.keys(clasesMedicion)) {
    const interruptor = $(`capa-${clase}`);
    interruptor.disabled = gruposMedicion[clase].getLayers().length === 0;
    alternarCapa(clase);
  }
  const area = bounds.getBounds();
  if (area.isValid()) map.fitBounds(area, {padding: [30, 30], maxZoom: 18});
}

function matClass(m) {
  const t = String(m || '').toLowerCase();
  if (t.includes('concret')) return 'concreto';
  if (t.includes('asfalt')) return 'asfalto';
  return 'no_confirmado';
}
const segStyle = (m, sel) => {
  const c = matClass(m);
  const base = {weight: sel ? 3 : 1, color: sel ? '#f59e0b' : '#073a7c', opacity: 1};
  if (c === 'asfalto') return {...base, fillColor: '#0a4da2', fillOpacity: sel ? .55 : .3};
  if (c === 'concreto') return {...base, color: sel ? '#f59e0b' : '#7a5c00', fillColor: '#d4a017', fillOpacity: .3, dashArray: '2 3'};
  return {...base, color: sel ? '#f59e0b' : '#555', fillColor: '#8a8f98', fillOpacity: .45, dashArray: '5 4'};
};
function marker(pt, color, label) {
  const ll = ptLatLng(pt);
  if (!ll) return;
  const m = L.marker(ll, {icon: L.divIcon({className: 'mk', html: `<span style="background:${color}"></span>`, iconSize: [16, 16]})});
  m.bindTooltip(esc(label), {permanent: false, direction: 'top'}).addTo(gMk);
  m.getElement()?.setAttribute('aria-label', label);
}
function ptLatLng(p) {
  if (!p) return null;
  if (Array.isArray(p)) return p.length >= 2 ? [p[1], p[0]] : null;           // [lon, lat]
  if (p.type === 'Point') return [p.coordinates[1], p.coordinates[0]];
  if (p.geometry) return ptLatLng(p.geometry);
  const lat = p.lat ?? p.latitude, lon = p.lon ?? p.lng ?? p.longitude;
  return lat != null && lon != null ? [lat, lon] : null;
}

function clearEstimacion() {
  gNeta.clearLayers(); gSeg.clearLayers(); gMk.clearLayers(); segLayers = {}; selId = null;
}

function draw(res) {
  clearEstimacion();
  const bounds = L.featureGroup();
  (res.vialidades || []).forEach((v) => {
    if (v.geometria) {
      const l = L.geoJSON(v.geometria, {style: {color: '#0a4da2', weight: 1, fillColor: '#0a4da2', fillOpacity: .22}, interactive: false});
      l.addTo(gNeta); bounds.addLayer(l);
    }
    if (v.correccion_superficie && v.geometria_concreto) {
      L.geoJSON(v.geometria_concreto, {style: {color: '#0a4da2', weight: 1, fillOpacity: .22}})
        .addTo(gNeta);
    }
    if (v.geometria_no_confirmado) {
      const l = L.geoJSON(v.geometria_no_confirmado, {style: {color: '#555', weight: 1, dashArray: '5 4', fillColor: '#8a8f98', fillOpacity: .5}, interactive: false});
      l.addTo(gNeta); bounds.addLayer(l);
    }
    (v.correccion_superficie ? [] : (v.segmentos || [])).forEach((s) => {
      if (!s.geometry) return;
      const l = L.geoJSON(s.geometry, {style: () => segStyle(s.material, false)});
      l.bindTooltip(`${esc(s.id)} · ${fmt(s.area_m2)} m² · ${fmt(s.ancho_m, 2)} m`, {sticky: true});
      l.on('click', () => selectSeg(s.id, true));
      l.addTo(gSeg); segLayers[s.id] = {layer: l, mat: s.material};
    });
    marker(v.inicio, '#1a9a4a', `Inicio: ${v.cruce_inicial || 'sin cruce identificado'}`);
    marker(v.fin, '#d92d20', `Fin: ${v.cruce_final || 'sin cruce identificado'}`);
  });
  [gNeta, gMk].forEach((g) => g.eachLayer((l) => bounds.addLayer(l)));
  try { const b = bounds.getBounds(); if (b.isValid()) map.fitBounds(b, {padding: [30, 30]}); } catch (e) { /* sin geometría */ }
}

function selectSeg(id, scroll) {
  if (selId && segLayers[selId]) segLayers[selId].layer.setStyle(segStyle(segLayers[selId].mat, false));
  document.querySelectorAll('tr.sel').forEach((r) => r.classList.remove('sel'));
  selId = id;
  const o = segLayers[id];
  if (o) { o.layer.setStyle(segStyle(o.mat, true)); o.layer.bringToFront(); try { map.fitBounds(o.layer.getBounds(), {maxZoom: 17, padding: [60, 60]}); } catch (e) { /* vacío */ } }
  const row = document.querySelector(`tr[data-id="${CSS.escape(id)}"]`);
  if (row) { row.classList.add('sel'); if (scroll) row.scrollIntoView({block: 'nearest'}); }
}

// ---------- Estado / UI ----------
function setStatus(msg, cls = '') { const s = $('status'); s.className = cls; s.innerHTML = cls === 'load' ? `<span class="spin"></span>${esc(msg)}` : esc(msg); }

function names() {
  const l = [$('q').value, ...$('lote').value.split('\n')].map((x) => x.trim()).filter(Boolean);
  return [...new Set(l)];
}

async function api(path, body, method = body === undefined ? 'GET' : 'POST') {
  const opciones = body instanceof FormData ? {method, body} : body === undefined ? {method} :
    {method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)};
  let r;
  try {
    r = await fetch(path, opciones);
  } catch (e) { throw new Error('No hay conexión con el servidor.'); }
  if (!r.ok) {
    let d = '';
    try { const j = await r.json(); d = Array.isArray(j.detail) ? j.detail.map((x) => (x.loc || []).slice(1).join('.') + ': ' + x.msg).join('; ') : j.detail; } catch (e) { /* no JSON */ }
    throw new Error(d || `Error ${r.status} del servidor.`);
  }
  return r;
}

let loteActivo = null;

async function ejecutarLote(tipo, body) {
  $('progresoLote').hidden = false;
  $('barraLote').max = body.nombres.length;
  $('barraLote').value = 0;
  $('textoLote').textContent = `0 de ${body.nombres.length} vialidades`;
  $('parcialesLote').replaceChildren();
  $('cancelarLote').disabled = true;
  let anteriores = -1;
  try {
    const {id} = await (await api('/api/lotes', {tipo, ...body})).json();
    loteActivo = id;
    $('cancelarLote').disabled = false;
    for (;;) {
      const lote = await (await api(`/api/lotes/${id}`)).json();
      if (lote.estado === 'cancelado') return null;
      if (lote.estado === 'error') throw new Error(lote.error);
      if (lote.estado === 'completo') return lote.resultado;
      if (anteriores !== lote.completadas) {
        anteriores = lote.completadas;
        $('barraLote').value = anteriores;
        $('textoLote').textContent = `${anteriores} de ${lote.total} vialidades · resultados provisionales`;
        const parciales = lote.parciales.filter(Boolean);
        $('parcialesLote').replaceChildren(...parciales.map((v) => {
          const li = document.createElement('li');
          const area = tipo === 'medicion' ? v.asfalto_m2 : v.neta_asfalto_m2;
          li.textContent = `${v.nombre_consultado} · ${v.error || (Number.isFinite(area) ? fmt(area) + ' m²' : 'Sin resultado')}`;
          return li;
        }));
        if (parciales.length) {
          if (tipo === 'medicion') drawMedicion({vialidades: parciales});
          else draw({vialidades: parciales});
        }
      }
      await new Promise((resolver) => setTimeout(resolver, 350));
    }
  } finally {
    loteActivo = null;
    $('progresoLote').hidden = true;
    $('parcialesLote').replaceChildren();
  }
}

$('cancelarLote').onclick = async () => {
  if (!loteActivo) return;
  $('cancelarLote').disabled = true;
  try { await api(`/api/lotes/${loteActivo}/cancelar`, {}); }
  catch (err) { $('cancelarLote').disabled = false; setStatus(err.message, 'err'); }
};

async function run(withOverrides) {
  if ($('go').disabled) return;
  const nombres = names();
  if (!nombres.length) { setStatus('Escriba al menos una vialidad.', 'err'); return; }
  if (nombres.length > 50) { setStatus('El lote admite máximo 50 vialidades.', 'err'); return; }
  const carril = $('carril').value ? parseFloat($('carril').value) : null;
  const params = {nombres, seg_m: parseInt($('seg').value, 10), ancho_carril_m: carril};
  const body = {...params};
  if (!carril) delete body.ancho_carril_m;
  if (withOverrides && Object.keys(state.overrides).length) body.overrides = state.overrides;
  $('go').disabled = true;
  $('modo').disabled = true;
  setStatus(withOverrides ? 'Recalculando con anchos corregidos…' : 'Consultando OpenStreetMap y calculando… puede tardar unos segundos.', 'load');
  try {
    const res = nombres.length > 1
      ? await ejecutarLote('estimacion', body)
      : await (await api('/api/analyze', body)).json();
    if (!res) {
      if (state.result) render(); else clearEstimacion();
      return setStatus('Lote cancelado.');
    }
    if (!withOverrides) { state.auto = res; state.overrides = {}; }
    else if (!state.auto) state.auto = null;
    state.params = params;
    estadoEdicion.estimacion.original = res;
    if (!withOverrides) estadoEdicion.estimacion.operaciones = [];
    state.result = await aplicarEdicion('estimacion', estadoEdicion.estimacion.operaciones);
    actualizarBasesPrograma();
    if (withOverrides) {
      state.history.push({fecha: new Date().toISOString(), correcciones: {...state.overrides}, neta_total_m2: res.totales?.neta_asfalto_m2 ?? null});
    }
    render();
    const n = (res.vialidades || []).length;
    setStatus(n ? `Listo: ${n} vialidad${n > 1 ? 'es' : ''} analizada${n > 1 ? 's' : ''}.` : 'Sin resultados.', n ? 'ok' : 'err');
  } catch (e) { setStatus(e.message, 'err'); }
  finally { $('go').disabled = false; $('modo').disabled = false; }
}

function autoOf(v) { return (state.auto?.vialidades || []).find((a) => a.nombre_consultado === v.nombre_consultado); }

function render() {
  const res = state.result;
  actualizarEdicion();
  if (state.modo !== 'estimacion' || !res) return;
  draw(res);
  $('exportCard').hidden = false;
  $('histBox').hidden = !state.history.length;
  $('hist').innerHTML = state.history.map((h) => `<li>${esc(new Date(h.fecha).toLocaleString('es-MX'))}: ${Object.keys(h.correcciones).length} ancho(s) corregido(s)${h.neta_total_m2 != null ? ` → neta ${fmt(h.neta_total_m2)} m²` : ''}</li>`).join('');
  const t = res.totales || {};
  const tot = (res.vialidades || []).length > 1 || Object.keys(t).length ? `<section class="card tot"><h2>Totales del lote</h2><dl>
    ${row('Superficie bruta', t.superficie_bruta_m2, 'm²')}${row('Excluidas', t.excluidas_m2, 'm²')}
    ${row('Neta asfalto', t.neta_asfalto_m2, 'm²', true)}${row('No confirmado', t.no_confirmado_m2, 'm²')}${row('Concreto hidráulico', t.concreto_m2, 'm²')}</dl></section>` : '';
  $('results').innerHTML = tot + (res.vialidades || []).map(vialHtml).join('');
  document.querySelectorAll('tbody tr').forEach((tr) => tr.addEventListener('click', (e) => { if (e.target.tagName !== 'INPUT') selectSeg(tr.dataset.id, false); }));
  document.querySelectorAll('input[data-seg]').forEach((i) => i.addEventListener('input', onEdit));
  document.querySelectorAll('button[data-recalc]').forEach((b) => b.addEventListener('click', () => run(true)));
}
const row = (k, v, u, big, decimales = 1) => v == null ? '' : `<dt>${esc(k)}</dt><dd${big ? ' class="big"' : ''}>${fmt(v, decimales)} ${u}</dd>`;

function vialHtml(v, i) {
  const alt = (v.alternativas || []).map((a) => esc(typeof a === 'string' ? a : (a.nombre || a.name || JSON.stringify(a))));
  const rg = v.rango_neta_m2;
  const rango = Array.isArray(rg) ? `${fmt(rg[0])} – ${fmt(rg[1])} m²` : (rg && typeof rg === 'object' ? `${fmt(rg.min ?? rg.minimo)} – ${fmt(rg.max ?? rg.maximo)} m²` : null);
  const confs = v.confianza_pct_longitud
    ? Object.entries(v.confianza_pct_longitud).map(([k, x]) => `${k} ${fmt(x, 0)} %`)
    : [...new Set((v.segmentos || []).map((s) => s.confianza).filter(Boolean))];
  const fuentes = v.fuentes ? (Array.isArray(v.fuentes) ? v.fuentes : Object.values(v.fuentes)).map((f) => esc(typeof f === 'string' ? f : JSON.stringify(f))) : [];
  const a = autoOf(v);
  let cmp = '';
  if (a && Object.keys(state.overrides).length === 0 && state.history.length) cmp = cmpHtml(a, v);
  else if (a && a !== v && v.neta_asfalto_m2 != null) cmp = cmpHtml(a, v);
  return `<section class="card" data-v="${i}"><h3>${esc(v.nombre_osm || v.nombre_consultado)}</h3>
  <div class="small"><b>Estimado por anchos supuestos</b> (cartografía OSM; no medido en imagen; sin porcentaje de precisión)</div>
  <div class="small">Consultado: ${esc(v.nombre_consultado)}${alt.length ? `<br>Alternativas: ${alt.join(', ')}` : ''}</div>
  <dl>
    <dt>Cruce inicial</dt><dd>${esc(v.cruce_inicial || 'sin cruce identificado')}</dd>
    <dt>Cruce final</dt><dd>${esc(v.cruce_final || 'sin cruce identificado')}</dd>
    ${row('Longitud corredor', v.longitud_corredor_m, 'm')}
    ${v.longitud_por_sentido_m != null ? `<dt>Longitud por sentido</dt><dd>${esc(typeof v.longitud_por_sentido_m === 'object' ? Object.entries(v.longitud_por_sentido_m).map(([k, x]) => `${k}: ${fmt(x)} m`).join(' · ') : fmt(v.longitud_por_sentido_m) + ' m')}</dd>` : ''}
    ${row('Superficie bruta', v.superficie_bruta_m2, 'm²')}${row('Excluidas', v.excluidas_m2, 'm²')}
    ${row('Neta asfalto', v.neta_asfalto_m2, 'm²', true)}${row('No confirmado', v.no_confirmado_m2, 'm²')}${row('Concreto', v.concreto_m2, 'm²')}
    ${rango ? `<dt>Rango neta (sensibilidad)</dt><dd>${rango}</dd>` : ''}
    ${confs.length ? `<dt>Confianza (% longitud)</dt><dd>${confs.map((c) => `<span class="conf">${esc(c)}</span>`).join(' ')}</dd>` : ''}
  </dl>
  ${compararSuperficie(v)}
  ${(v.advertencias || []).map((w) => `<div class="warn">⚠ ${esc(w)}</div>`).join('')}
  ${fuentes.length ? `<details><summary>Fuentes</summary><ul>${fuentes.map((f) => `<li>${f}</li>`).join('')}</ul></details>` : ''}
  <div class="tablewrap" tabindex="0" role="region" aria-label="Segmentos de vialidad"><table><thead><tr><th class="l">ID</th><th>Sent.</th><th>km</th><th>Carr.</th><th>Ancho m</th><th class="l">Fuente</th><th class="l">Mat.</th><th>m²</th></tr></thead><tbody>
  ${(v.segmentos || []).map((s) => segRow(s)).join('')}</tbody></table></div>
  <button data-recalc style="margin-top:8px">Recalcular con anchos corregidos</button>
  <div class="cmp" id="cmp-${i}" ${cmp ? '' : 'hidden'}>${cmp}</div></section>`;
}
function segRow(s) {
  const ov = state.overrides[s.id];
  return `<tr data-id="${esc(s.id)}"><td>${esc(s.id)}</td><td>${esc(s.sentido)}</td><td>${fmt(s.km_ini, 2)}–${fmt(s.km_fin, 2)}</td><td>${esc(s.carriles ?? '')}</td>
  <td><input type="number" step="0.1" min="1" max="100" data-seg="${esc(s.id)}" data-orig="${esc(s.ancho_m)}" value="${esc(ov ?? s.ancho_m)}" class="${ov != null ? 'mod' : ''}" aria-label="Ancho del segmento ${esc(s.id)}"></td>
  <td class="l">${esc(s.fuente_ancho)}</td><td class="l">${esc(s.material)}</td><td>${fmt(s.area_m2)}</td></tr>`;
}
function cmpHtml(a, v) {
  const x = a.neta_asfalto_m2, y = v.neta_asfalto_m2;
  if (x == null || y == null) return '';
  const d = y - x, p = x ? d / x * 100 : 0, c = d >= 0 ? 'pos' : 'neg';
  return `<b>Automático vs corregido</b><br>Automático: ${fmt(x)} m² · Corregido: ${fmt(y)} m² · <span class="${c}">Δ ${d >= 0 ? '+' : ''}${fmt(d)} m² (${d >= 0 ? '+' : ''}${fmt(p, 2)} %)</span>`;
}
function onEdit(e) {
  const i = e.target, id = i.dataset.seg, orig = parseFloat(i.dataset.orig), val = parseFloat(i.value);
  if (isFinite(val) && val > 0 && val <= 100 && Math.abs(val - orig) > 1e-9) { state.overrides[id] = val; i.classList.add('mod'); }
  else { delete state.overrides[id]; i.classList.remove('mod'); }
}

// ---------- Medición por imagen ----------
async function listarOrtofotos(seleccion = $('ortofoto').value) {
  const ortofotos = await (await api('/api/ortofotos')).json();
  const selector = $('ortofoto');
  selector.replaceChildren(new Option('Seleccione una ortofoto', ''));
  for (const orto of ortofotos) {
    const etiqueta = [orto.fuente, orto.fecha, `GSD ${fmt(orto.gsd_m, 3)} m`].filter(Boolean).join(' · ');
    selector.add(new Option(etiqueta, orto.id));
  }
  selector.value = ortofotos.some((orto) => orto.id === seleccion) ? seleccion : '';
  state.ortofotos = ortofotos;
  actualizarFechasExtra();
}

function actualizarFechasExtra() {
  const extra = $('ortofotosExtra');
  const marcadas = new Set([...extra.selectedOptions].map((o) => o.value));
  const referencia = $('ortofoto').value;
  extra.replaceChildren();
  for (const orto of state.ortofotos || []) {
    if (orto.id === referencia) continue;
    const etiqueta = [orto.fecha, orto.fuente, `GSD ${fmt(orto.gsd_m, 3)} m`].filter(Boolean).join(' · ');
    const opcion = new Option(etiqueta, orto.id);
    opcion.selected = marcadas.has(orto.id);
    extra.add(opcion);
  }
}
$('ortofoto').addEventListener('change', actualizarFechasExtra);

$('subirOrtofoto').addEventListener('submit', async (e) => {
  e.preventDefault();
  const form = e.currentTarget;
  const boton = form.querySelector('button');
  const archivos = [...$('archivoOrtofoto').files];
  const mosaico = archivos.length > 1 || archivos.some((f) => /\.zip$/i.test(f.name));
  const body = new FormData();
  for (const campo of ['fuente', 'licencia', 'fecha']) {
    const valor = new FormData(form).get(campo);
    if (valor) body.append(campo, valor);
  }
  for (const f of archivos) body.append(mosaico ? 'archivos' : 'archivo', f);
  boton.disabled = true;
  $('statusOrtofoto').textContent = mosaico ? 'Uniendo y validando las teselas…' : 'Cargando y validando la ortofoto…';
  try {
    const orto = await (await api(mosaico ? '/api/ortofotos/mosaico' : '/api/ortofotos', body)).json();
    await listarOrtofotos(orto.id);
    form.reset();
    const n = orto.teselas?.length;
    $('statusOrtofoto').textContent = mosaico
      ? `Mosaico registrado${n ? ` (${n} teselas)` : ''}${orto.fecha_min ? `; imágenes de ${orto.fecha_min} a ${orto.fecha_max}` : ''}.`
      : 'Ortofoto registrada.';
  } catch (err) {
    $('statusOrtofoto').textContent = err.message;
  } finally {
    boton.disabled = false;
  }
});

async function medir() {
  if ($('go').disabled) return;
  const nombres = names();
  const ortofoto_id = $('ortofoto').value;
  if (!nombres.length || nombres.length > 50) return setStatus('Escriba entre 1 y 50 vialidades.', 'err');
  if (!ortofoto_id) return setStatus('Seleccione o cargue una ortofoto.', 'err');
  $('go').disabled = true;
  $('modo').disabled = true;
  setStatus('Midiendo la superficie en la ortofoto…', 'load');
  try {
    const body = {nombres, ortofoto_id};
    const adicionales = [...$('ortofotosExtra').selectedOptions].map((o) => o.value);
    if (adicionales.length) body.ortofoto_ids = [ortofoto_id, ...adicionales];
    const resultado = nombres.length > 1
      ? await ejecutarLote('medicion', body)
      : await (await api('/api/medir', body)).json();
    if (!resultado) {
      if (state.medicion) renderMedicion(); else drawMedicion({vialidades: []});
      return setStatus('Lote cancelado.');
    }
    estadoEdicion.medicion = {original: resultado, operaciones: []};
    state.medicion = resultado;
    actualizarBasesPrograma();
    renderMedicion();
    const correctas = state.medicion.vialidades.filter((v) => !v.error).length;
    setStatus(`Vialidades medidas: ${correctas} de ${state.medicion.vialidades.length}.`, correctas ? 'ok' : 'err');
  } catch (err) {
    setStatus(err.message, 'err');
  } finally {
    $('go').disabled = false;
    $('modo').disabled = false;
  }
}

function renderMedicion() {
  const resultado = state.medicion;
  actualizarEdicion();
  if (!resultado) return;
  drawMedicion(resultado);
  $('capasMedicion').hidden = false;
  $('exportCard').hidden = false;
  const imagen = resultado.ortofoto;
  $('results').innerHTML = `<section class="card"><h2>Imagen de referencia</h2><dl>
    <dt>Fuente</dt><dd>${esc(imagen.fuente)}</dd><dt>Licencia</dt><dd>${esc(imagen.licencia)}</dd>
    <dt>Fecha</dt><dd>${esc(imagen.fecha || 'Sin fecha')}</dd>${row('GSD', imagen.gsd_m, 'm/píxel', false, 3)}
    </dl></section>` + resultado.vialidades.map((v) => {
    const encabezado = `<section class="card"><h3>${esc(v.nombre_osm || v.nombre_consultado)}</h3>`;
    if (v.error) return encabezado + `<p class="warn">${esc(v.error)}</p></section>`;
    const excluidas = v.excluidas_m2 || {};
    const banderas = v.banderas || [];
    const noSep = banderas.includes('concreto_no_separable');
    const parcial = v.cobertura_imagen_pct != null && v.cobertura_imagen_pct < 100;
    const concreto = noSep ? '<dt>Concreto</dt><dd>no separable (el modelo no distingue asfalto de concreto; no equivale a 0 m²)</dd>' : row('Concreto medido', v.concreto_m2, 'm²');
    if (medicionContextual(v)) {
      return encabezado + `<dl>
        ${row('Asfalto total', v.asfalto_total_m2 ?? v.asfalto_m2, 'm²', true)}
        ${row('Directo', v.asfalto_directo_m2, 'm²')}${row('Inferido', v.asfalto_inferido_m2, 'm²')}
        ${inferencia(v).map(([k, n]) => row(k, n, 'm²')).join('')}
        ${v.recuperado_multitemporal_m2 != null ? row('Recuperado multitemporal (incluido en directo)', v.recuperado_multitemporal_m2, 'm²') + `<dt>Fechas usadas</dt><dd>${esc((v.fechas_multitemporal || []).join(', ') || 'ninguna')}</dd>` + (v.cobertura_otras_fechas_pct != null ? row('Fuera de la referencia cubierto por otras fechas (no medido)', v.cobertura_otras_fechas_pct, '%') : '') : ''}
        ${row('Excluido', v.excluido_m2, 'm²')}${row('Incierto', v.incierto_m2, 'm²')}
        ${row('Cobertura de imagen', v.cobertura_imagen_pct, '%')}
        </dl>${compararSuperficie(v)}
        ${(v.advertencias || []).map(aviso => `<p class="warn">${esc(aviso)}</p>`).join('')}</section>`;
    }
    return encabezado + `<p class="small"><b>Medido en imagen</b> (segmentación por píxel, sin validación de campo; sin porcentaje de precisión)</p>
      ${parcial ? `<p class="warn">⚠ Cobertura parcial: solo ${fmt(v.cobertura_imagen_pct, 1)} % de la vialidad está dentro de la imagen; el resto no está medido.</p>` : ''}<dl>
      ${row('Material sin confirmar', v.no_confirmado_m2, 'm²')}
      ${row('Asfalto medido', v.asfalto_m2, 'm²', true)}${concreto}
      ${row('Desconocido', v.desconocido_m2, 'm²')}${row('Fuera de imagen', v.fuera_de_imagen_m2, 'm²')}
      ${row('Banqueta', excluidas.banqueta, 'm²')}${row('Camellón', excluidas.camellon, 'm²')}
      ${row('Vegetación', excluidas.vegetacion, 'm²')}${row('Otro', excluidas.otro, 'm²')}
      ${row('Cobertura de imagen', v.cobertura_imagen_pct, '%')}
      <dt>Modelo</dt><dd>${esc(v.modelo)} ${esc(v.version)}</dd>
      ${v.metodo ? `<dt>Método</dt><dd>${esc(v.metodo)}</dd>` : ''}
      ${banderas.length ? `<dt>Banderas</dt><dd>${banderas.map((b) => `<span class="conf">${esc(b)}</span>`).join(' ')}</dd>` : ''}</dl>
      ${compararSuperficie(v)}
      ${(v.advertencias || []).map((aviso) => `<p class="warn">${esc(aviso)}</p>`).join('')}</section>`;
  }).join('');
}

function exportarMedicion() {
  const resultado = state.medicion;
  const estimados = new Set(state.params?.nombres || []);
  const coincide = resultado.vialidades.length === estimados.size &&
    resultado.vialidades.every((v) => estimados.has(v.nombre_consultado));
  return coincide && state.result
    ? {estimacion_cartografica: state.result, medicion_ia: resultado}
    : resultado;
}

function cambiarModo() {
  state.modo = $('modo').value;
  const imagen = state.modo === 'medicion';
  $('opcionesMedicion').hidden = !imagen;
  $('opcionesEstimacion').hidden = imagen;
  $('ortofotoCard').hidden = !imagen;
  $('ortofoto').disabled = !imagen;
  $('ortofotosExtra').disabled = !imagen;
  $('go').textContent = imagen ? 'Medir superficie' : 'Calcular superficie';
  $('capasMedicion').hidden = true;
  $('exportCard').hidden = true;
  $('results').replaceChildren();
  document.querySelectorAll('button[data-fmt]:not([data-fmt="xlsx"])').forEach((b) => { b.hidden = imagen; });
  clearEstimacion();
  for (const clase of Object.keys(clasesMedicion)) alternarCapa(clase);
  setStatus('');
  if (imagen) {
    renderMedicion();
    listarOrtofotos().catch((e) => { $('statusOrtofoto').textContent = e.message; });
  } else render();
}

// ---------- Programa de bacheo ----------
const formularioPrograma = $('programaForm');
const basePrograma = $('basePrograma');
const camposPrograma = [...formularioPrograma.querySelectorAll('input')];
const etiquetasBase = {medicion: 'Medición IA', medicion_total: 'Medición IA · Total',
  medicion_directa: 'Medición IA · Solo directo', estimacion: 'Estimación cartográfica'};
let basesPrograma = {};

function actualizarBasesPrograma(preferida) {
  const superficies = (resultado, campo) => (resultado?.vialidades || [])
    .filter((v) => !v.error && v.encontrada !== false && Number.isFinite(v[campo]))
    .map((v) => ({nombre: v.nombre_osm || v.nombre_consultado, neta_asfalto_m2: v[campo]}));
  basesPrograma = {
    ...((state.medicion?.vialidades || []).some(medicionContextual)
      ? {
          medicion_total: (state.medicion.vialidades || []).filter(v => !v.error &&
            Number.isFinite(v.asfalto_total_m2 ?? v.asfalto_m2)).map(v => ({
              nombre: v.nombre_osm || v.nombre_consultado, neta_asfalto_m2: v.asfalto_total_m2 ?? v.asfalto_m2,
            })),
          medicion_directa: state.medicion.vialidades.filter(v => !v.error).every(v =>
            Number.isFinite(v.asfalto_directo_m2)) ? superficies(state.medicion, 'asfalto_directo_m2') : [],
        }
      : {medicion: superficies(state.medicion, 'asfalto_m2')}),
    estimacion: superficies(state.result, 'neta_asfalto_m2'),
  };
  const disponibles = Object.keys(basesPrograma).filter((base) => basesPrograma[base].length);
  basePrograma.replaceChildren(...disponibles.map((base) => new Option(etiquetasBase[base], base)));
  basePrograma.value = disponibles.includes(preferida) ? preferida : (disponibles[0] || '');
  $('programaCard').hidden = !disponibles.length;
  limpiarPrograma();
}

function limpiarPrograma() {
  $('tablaPrograma').replaceChildren();
  $('estadoPrograma').textContent = '';
}

function datosPrograma() {
  return Object.fromEntries(camposPrograma.filter((campo) => campo.value !== '')
    .map((campo) => [campo.name, campo.valueAsNumber]));
}

function solicitudPrograma() {
  const base = basePrograma.value;
  return {vialidades: basesPrograma[base], parametros: datosPrograma(), base: etiquetasBase[base]};
}

formularioPrograma.addEventListener('input', limpiarPrograma);
basePrograma.addEventListener('change', limpiarPrograma);
formularioPrograma.addEventListener('submit', async (e) => {
  e.preventDefault();
  const solicitud = solicitudPrograma();
  const boton = $('calcularPrograma');
  boton.disabled = true;
  $('estadoPrograma').textContent = 'Calculando programa…';
  try {
    const res = await (await api('/api/presupuesto', solicitud)).json();
    if (JSON.stringify(solicitud) !== JSON.stringify(solicitudPrograma())) return;
    const columnas = [
      ['superficie_carpeta_m2', 'Carpeta (m²)'], ['bacheo_m2', 'A bachear (m²)'],
      ['mezcla_m3', 'Mezcla (m³)'], ['toneladas', 'Mezcla (t)'],
      ['costo_por_tonelada', 'Costo por tonelaje'], ['costo_por_m2', 'Costo por superficie'], ['dias', 'Días'],
    ];
    const filas = (v) => `<tr><th scope="row">${esc(v.nombre)}</th>${columnas.map(([clave]) =>
      `<td>${fmt(v[clave], clave === 'dias' ? 0 : 2)}</td>`).join('')}</tr>`;
    $('tablaPrograma').innerHTML = `<div class="tablewrap" tabindex="0" role="region" aria-label="Programa de bacheo"><table class="programa-tabla">
      <thead><tr><th scope="col">Vialidad</th>${columnas.map(([, nombre]) =>
        `<th scope="col">${nombre}</th>`).join('')}</tr></thead>
      <tbody>${res.vialidades.map(filas).join('')}</tbody>
      <tfoot>${filas({nombre: 'Total', ...res.totales})}</tfoot></table></div>`;
    $('estadoPrograma').textContent = `Base: ${res.base}. Los costos son alternativas de cálculo.`;
  } catch (err) {
    if (JSON.stringify(solicitud) === JSON.stringify(solicitudPrograma())) $('estadoPrograma').textContent = err.message;
  } finally {
    boton.disabled = false;
  }
});

// ---------- Exportación ----------
async function exportFmt(f) {
  const resultado = state.modo === 'medicion' ? state.medicion && exportarMedicion() : state.result;
  if (!resultado) return;
  setStatus(`Generando ${f.toUpperCase()}…`, 'load');
  try {
    const payload = {resultado};
    if (f === 'xlsx' && basePrograma.value && formularioPrograma.checkValidity()) {
      payload.presupuesto = solicitudPrograma();
    }
    const r = await api(`/api/export/${f}`, payload);
    const blob = await r.blob();
    download(blob, `platinus.${f}`);
    setStatus(`${f.toUpperCase()} descargado.`, 'ok');
  } catch (e) { setStatus(e.message, 'err'); }
}
function download(blob, name) {
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name;
  document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

// ---------- Edición de superficie ----------
let estadoEdicion = {estimacion: {operaciones: []}, medicion: {operaciones: []}};
let dibujoActivo = null;
let operacionActiva = null;
let guardandoSuperficie = false;

function compararSuperficie(v) {
  const c = v.correccion_superficie;
  if (!c) return '';
  const delta = c.delta_pct == null ? '' : ` · Δ ${fmt(c.delta_pct, 2)} %`;
  return `<p class="cmp"><strong>Corrección manual</strong><br>
    Pavimento automático ${fmt(c.automatico_m2, 2)} m² · corregido ${fmt(c.corregido_m2, 2)} m²${delta}</p>`;
}

function actualizarEdicion() {
  const edicion = estadoEdicion[state.modo];
  const resultado = state.modo === 'medicion' ? state.medicion : state.result;
  const selector = $('vialCorreccion');
  const actual = selector.value;
  const vias = resultado?.vialidades || [];
  selector.replaceChildren(...vias.map(v =>
    new Option(v.nombre_osm || v.nombre_consultado, v.nombre_consultado)));
  if (vias.some(v => v.nombre_consultado === actual)) selector.value = actual;
  $('edicionSuperficie').hidden = !vias.length;
  $('deshacerCorreccion').disabled = !edicion.operaciones.length || guardandoSuperficie;
  $('dibujarCorreccion').disabled = !L.Draw || guardandoSuperficie;
}

async function aplicarEdicion(modo, operaciones) {
  const original = estadoEdicion[modo].original;
  if (!operaciones.length) return original;
  return (await api('/api/correcciones', {resultado: original, operaciones})).json();
}

async function fijarOperaciones(modo, operaciones) {
  if (guardandoSuperficie) return;
  guardandoSuperficie = true;
  actualizarEdicion();
  try {
    const resultado = await aplicarEdicion(modo, operaciones);
    estadoEdicion[modo].operaciones = operaciones;
    if (modo === 'medicion') state.medicion = resultado;
    else state.result = resultado;
    actualizarBasesPrograma();
    if (state.modo === 'medicion') renderMedicion(); else render();
    $('avisoCorreccion').textContent = 'Cambios aplicados. Guarda el proyecto para versionarlos.';
  } catch (err) { $('avisoCorreccion').textContent = err.message; }
  finally { guardandoSuperficie = false; actualizarEdicion(); }
}

$('tipoCorreccion').onchange = () => {
  const tipo = $('tipoCorreccion').value;
  $('campoClaseCorreccion').hidden = !['agregar', 'tramo'].includes(tipo);
  $('campoAnchoCorreccion').hidden = tipo !== 'tramo';
};

$('dibujarCorreccion').onclick = () => {
  if (dibujoActivo) dibujoActivo.disable();
  const tipo = $('tipoCorreccion').value;
  const ancho = $('anchoCorreccion').valueAsNumber;
  if (tipo === 'tramo' && !(ancho > 0 && ancho <= 100)) {
    $('avisoCorreccion').textContent = 'Indica un ancho mayor que cero y de hasta 100 m.';
    return;
  }
  const limite = tipo === 'inicio' || tipo === 'fin';
  const Modo = limite ? L.Draw.Marker : tipo === 'tramo' ? L.Draw.Polyline : L.Draw.Polygon;
  operacionActiva = {
    modo: state.modo, vialidad: $('vialCorreccion').value, tipo: limite ? 'limite' : tipo,
    clase: $('claseCorreccion').value, extremo: limite ? tipo : null,
    ancho_m: tipo === 'tramo' ? ancho : null,
  };
  dibujoActivo = new Modo(map, {allowIntersection: false});
  dibujoActivo.enable();
  $('terminarCorreccion').hidden = limite;
  $('avisoCorreccion').textContent = limite ? 'Marca el nuevo límite en el mapa.'
    : 'Marca los vértices y pulsa el último punto para terminar la línea o el primero para cerrar el polígono.';
};

$('terminarCorreccion').onclick = () => dibujoActivo?.completeShape();
map.on('draw:drawstop', () => { $('terminarCorreccion').hidden = true; });
map.on('draw:created', (evento) => {
  if (!operacionActiva) return;
  const {modo, ...datos} = operacionActiva;
  operacionActiva = null;
  const operacion = {...datos, geometria: evento.layer.toGeoJSON(8).geometry};
  fijarOperaciones(modo, [...estadoEdicion[modo].operaciones, operacion]);
});
$('deshacerCorreccion').onclick = () => {
  const modo = state.modo;
  fijarOperaciones(modo, estadoEdicion[modo].operaciones.slice(0, -1));
};

// ---------- Proyecto ----------
let proyectoActual = null;
let proyectoOcupado = false;
const selectorProyecto = $('proyectoServidor');
const projectObj = () => ({
  version: 1, guardado: new Date().toISOString(), vialidades: names(),
  params: state.params, result: state.result, auto: state.auto,
  overrides: state.overrides, history: state.history, medicion: state.medicion,
  presupuesto: {base: basePrograma.value, parametros: datosPrograma()},
  correcciones_superficie: estadoEdicion,
});

function applyProject(p) {
  if (!Array.isArray(p?.vialidades) && !Array.isArray(p?.result?.vialidades) && !Array.isArray(p?.medicion?.vialidades)) {
    throw new Error('Archivo de proyecto no válido.');
  }
  state.params = p.params || null; state.result = p.result || null; state.auto = p.auto || null;
  state.medicion = p.medicion || null;
  estadoEdicion = p.correcciones_superficie || {
    estimacion: {original: state.result, operaciones: []},
    medicion: {original: state.medicion, operaciones: []},
  };
  state.overrides = p.overrides || {}; state.history = Array.isArray(p.history) ? p.history : [];
  $('q').value = '';
  $('lote').value = (p.vialidades || p.params?.nombres || []).join('\n');
  $('seg').value = String(p.params?.seg_m || 100);
  $('carril').value = p.params?.ancho_carril_m || '';
  for (const campo of camposPrograma) campo.value = p.presupuesto?.parametros?.[campo.name] ?? '';
  actualizarBasesPrograma(p.presupuesto?.base);
  $('modo').value = state.medicion && (!state.result || p.presupuesto?.base?.startsWith('medicion')) ? 'medicion' : 'estimacion';
  cambiarModo();
}

function fijarProyecto(proyecto) {
  proyectoActual = proyecto;
  $('versionProyecto').textContent = proyecto ? `Versión guardada: ${proyecto.version}` : '';
  $('reporteProyecto').hidden = !proyecto;
  $('reporteProyecto').href = proyecto ? `/api/proyectos/${proyecto.id}/reporte.pdf` : '#';
  $('historialServidor').hidden = !proyecto;
  if (!proyecto) $('comparacionProyecto').replaceChildren();
}

async function listarProyectos(preferido = selectorProyecto.value) {
  const lista = await (await api('/api/proyectos')).json();
  selectorProyecto.replaceChildren(new Option('Selecciona un proyecto', ''),
    ...lista.map((p) => new Option(p.nombre, p.id)));
  selectorProyecto.value = lista.some((p) => p.id === preferido) ? preferido : '';
}

async function historialProyecto() {
  const {versiones} = await (await api(`/api/proyectos/${proyectoActual.id}/historial`)).json();
  $('versionesProyecto').replaceChildren(...versiones.map((v) => {
    const li = document.createElement('li');
    const fecha = new Date(v.fecha).toLocaleString('es-MX');
    const cambio = v.restaurada_de ? ` · Restaurada desde v${v.restaurada_de}` : '';
    li.textContent = `v${v.version} · ${fecha}${v.autor ? ` · ${v.autor}` : ''}${cambio}`;
    return li;
  }));
  for (const id of ['desdeProyecto', 'hastaProyecto']) {
    $(id).replaceChildren(...versiones.map((v) => new Option(`v${v.version}`, v.version)));
  }
  if (versiones.length > 1) $('desdeProyecto').selectedIndex = 1;
  $('comparacionProyecto').replaceChildren();
}

async function operarProyecto(accion) {
  if (proyectoOcupado) return;
  proyectoOcupado = true;
  $('proyecto').setAttribute('aria-busy', 'true');
  try { await accion(); }
  catch (e) { setStatus(e.message, 'err'); }
  finally { proyectoOcupado = false; $('proyecto').removeAttribute('aria-busy'); }
}

async function guardarProyecto(comoNuevo) {
  const nombre = $('nombreProyecto').value.trim();
  if (!nombre) throw new Error('Escribe un nombre para el proyecto.');
  const autor = $('autorProyecto').value.trim() || null;
  const cuerpo = {nombre, autor, datos: projectObj()};
  const actual = comoNuevo ? null : proyectoActual;
  if (actual) cuerpo.version = actual.version;
  const url = actual ? `/api/proyectos/${actual.id}` : '/api/proyectos';
  const proyecto = await (await api(url, cuerpo, actual ? 'PUT' : 'POST')).json();
  fijarProyecto(proyecto);
  await Promise.all([listarProyectos(proyecto.id), historialProyecto()]);
  setStatus('Versión guardada en el servidor.', 'ok');
}

$('save').onclick = () => operarProyecto(() => guardarProyecto(false));
$('guardarNuevo').onclick = () => operarProyecto(() => guardarProyecto(true));
$('load').onclick = () => operarProyecto(async () => {
  if (!selectorProyecto.value) throw new Error('Selecciona un proyecto para abrir.');
  const p = await (await api(`/api/proyectos/${selectorProyecto.value}`)).json();
  applyProject(p.datos);
  $('nombreProyecto').value = p.nombre;
  fijarProyecto(p);
  await historialProyecto();
  setStatus('Proyecto abierto.', 'ok');
});

$('eliminarProyecto').onclick = () => operarProyecto(async () => {
  const id = selectorProyecto.value;
  if (!id) throw new Error('Selecciona un proyecto para eliminar.');
  if (!window.confirm(`¿Eliminar «${selectorProyecto.selectedOptions[0].text}» y su historial?`)) return;
  await api(`/api/proyectos/${id}`, undefined, 'DELETE');
  if (id === proyectoActual?.id) fijarProyecto(null);
  await listarProyectos('');
  setStatus('Proyecto eliminado del servidor.', 'ok');
});

$('compararProyecto').onclick = () => operarProyecto(async () => {
  const desde = $('desdeProyecto').value, hasta = $('hastaProyecto').value;
  const url = `/api/proyectos/${proyectoActual.id}/historial?desde=${desde}&hasta=${hasta}`;
  const cambios = await (await api(url)).json();
  const areas = cambios.superficies.map((v) => {
    const base = etiquetasBase[v.modalidad === 'medicion' ? 'medicion' : 'estimacion'];
    return `<li>${esc(v.vialidad)} · ${base} · ${fmt(v.antes_m2, 2)} → ${fmt(v.despues_m2, 2)} m²
      · Δ ${fmt(v.delta_m2, 2)} m²</li>`;
  });
  const segmentos = cambios.segmentos.map((s) => `<li>${esc(s.vialidad)} · ${esc(s.segmento)}
    · Ancho ${fmt(s.ancho_antes_m, 2)} → ${fmt(s.ancho_despues_m, 2)} m
    · Área ${fmt(s.area_antes_m2, 2)} → ${fmt(s.area_despues_m2, 2)} m²
    · Δ ${fmt(s.delta_m2, 2)} m²</li>`);
  const otros = [
    ['nombre_cambio', 'Nombre del proyecto'], ['vialidades_cambiaron', 'Lista de vialidades'],
    ['correcciones_cambiaron', 'Anchos manuales'], ['superficie_editada', 'Correcciones de superficie'], ['presupuesto_cambio', 'Parámetros de bacheo'],
  ].filter(([clave]) => cambios[clave]).map(([, texto]) => `<li>${texto}</li>`);
  const items = [...areas, ...segmentos, ...otros];
  $('comparacionProyecto').innerHTML = `<p>v${desde} → v${hasta} · ${cambios.total_segmentos} segmentos con cambios</p>
    ${items.length ? `<ul>${items.join('')}</ul>` : '<p>Sin diferencias en superficies, segmentos o parámetros.</p>'}
    ${cambios.total_segmentos > segmentos.length ? '<p>Se muestran los primeros 100 segmentos.</p>' : ''}`;
});

$('restaurarProyecto').onclick = () => operarProyecto(async () => {
  const {id, version} = proyectoActual;
  const origen = $('desdeProyecto').value;
  const autor = $('autorProyecto').value.trim() || null;
  const p = await (await api(`/api/proyectos/${id}/restaurar/${origen}`, {version_actual: version, autor})).json();
  applyProject(p.datos);
  $('nombreProyecto').value = p.nombre;
  fijarProyecto(p);
  await Promise.all([listarProyectos(id), historialProyecto()]);
  setStatus(`Versión ${origen} restaurada como v${p.version}.`, 'ok');
});

function importarProyecto(datos) {
  applyProject(datos);
  fijarProyecto(null);
  selectorProyecto.value = '';
  $('nombreProyecto').value = '';
}

$('expJson').onclick = () => {
  download(new Blob([JSON.stringify(projectObj(), null, 1)], {type: 'application/json'}), 'proyecto-platinus.json');
};
$('impJson').onclick = () => $('file').click();
$('file').onchange = async (e) => {
  const f = e.target.files[0]; e.target.value = '';
  if (!f) return;
  try { importarProyecto(JSON.parse(await f.text())); setStatus('Proyecto importado.', 'ok'); }
  catch (err) { setStatus(err.message.startsWith('Archivo') ? err.message : 'El archivo no es un JSON válido.', 'err'); }
};
try { $('cargarLegado').hidden = !localStorage.getItem(KEY); }
catch { $('cargarLegado').hidden = true; }
$('cargarLegado').onclick = () => operarProyecto(async () => {
  importarProyecto(JSON.parse(localStorage.getItem(KEY)));
  setStatus('Copia del navegador abierta. Guarda el proyecto para crear su primera versión.', 'ok');
});
listarProyectos().catch((e) => setStatus(e.message, 'err'));

// ---------- Eventos ----------
instalarLeyenda();
$('modo').addEventListener('change', cambiarModo);
$('form').addEventListener('submit', (e) => {
  e.preventDefault();
  if (state.modo === 'medicion') medir();
  else run(false);
});
document.querySelectorAll('button[data-fmt]').forEach((b) => b.addEventListener('click', () => exportFmt(b.dataset.fmt)));
const panel = $('panel');
const vistaMovil = window.matchMedia('(max-width: 820px)');
function sincronizarPanel() {
  const cerrado = vistaMovil.matches && panel.classList.contains('min');
  $('contenidoPanel').inert = cerrado;
  $('togglePanel').setAttribute('aria-expanded', String(!cerrado));
  $('handle').setAttribute('aria-expanded', String(!cerrado));
}
function alternarPanel() {
  panel.classList.toggle('min');
  sincronizarPanel();
}
$('togglePanel').onclick = alternarPanel;
$('handle').onclick = alternarPanel;
document.querySelector('.saltar').onclick = () => {
  panel.classList.remove('min');
  sincronizarPanel();
};
vistaMovil.addEventListener('change', sincronizarPanel);
sincronizarPanel();
window.addEventListener('resize', () => map.invalidateSize());

fetch('/api/prioritarias').then((r) => r.ok ? r.json() : null).then((d) => {
  if (d && $('sugerencias')) $('sugerencias').replaceChildren(...d.prioritarias.map((n) => Object.assign(document.createElement('option'), {value: n})));
}).catch(() => {});
