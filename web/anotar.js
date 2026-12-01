'use strict';

const $ = (id) => document.getElementById(id);
const clases = [
  ['Desconocido', '#64748b'], ['Asfalto', '#185aa8'], ['Concreto', '#9ca3af'],
  ['Banqueta / peatonal', '#d09a04'], ['Camellón / isleta', '#107644'],
  ['Vegetación', '#46a351'], ['Otro', '#835941'],
];
const ortos = $('ortofotoAnotar'), selector = $('poligonoAnotar'), clase = $('claseAnotar');
clase.replaceChildren(...clases.map(([nombre], i) => new Option(nombre, i)));
const mapa = L.map('map', {maxZoom: 24}).setView([29.0892, -110.9613], 12);
const etiquetas = L.featureGroup().addTo(mapa);
const corredor = L.geoJSON(null, {interactive: false, style: {color: '#00d8ff', weight: 2, fillOpacity: 0.05}})
  .addTo(mapa);
const capas = new Map();
let ortofotos = [], foto = null, control = null, coleccion = null;

function estado(texto, error = false) {
  $('status').textContent = texto;
  $('status').className = error ? 'err' : '';
}

async function api(url, method = 'GET', datos) {
  const opciones = datos === undefined ? {method} : {
    method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(datos),
  };
  const resp = await fetch(url, opciones);
  if (!resp.ok) {
    const detalle = (await resp.json().catch(() => ({}))).detail;
    throw new Error(typeof detalle === 'string' ? detalle : `La operación devolvió HTTP ${resp.status}.`);
  }
  return resp.status === 204 ? null : resp.json();
}

function seleccion(id, acercar = false) {
  selector.value = id;
  const escogida = capas.get(id);
  $('guardarEtiqueta').disabled = !escogida;
  $('eliminarEtiqueta').disabled = !escogida;
  for (const [clave, capa] of capas) capa.setStyle({weight: clave === id ? 4 : 2});
  if (escogida) {
    clase.value = escogida.feature.properties.clase;
    $('autorAnotar').value = escogida.feature.properties.autor || '';
    if (acercar) mapa.fitBounds(escogida.getBounds(), {maxZoom: 22});
  }
}

async function listarEtiquetas(ortofotoId, id = '') {
  const datos = await api(`/api/anotaciones?ortofoto_id=${ortofotoId}`);
  if (ortos.value !== ortofotoId) return;
  coleccion = datos;
  etiquetas.clearLayers();
  capas.clear();
  selector.replaceChildren(new Option('Selecciona un polígono', ''));
  for (const f of datos.features) {
    const color = clases[f.properties.clase][1];
    const capa = L.GeoJSON.geometryToLayer(f);
    capa.feature = f;
    capa.setStyle({color, fillOpacity: 0.25, weight: 2});
    capa.on('click', () => seleccion(f.id));
    etiquetas.addLayer(capa);
    capas.set(f.id, capa);
    selector.add(new Option(`${clases[f.properties.clase][0]} · ${f.id.slice(0, 8)}`, f.id));
  }
  seleccion(id);
  $('exportarEtiquetas').disabled = !datos.features.length;
}

async function cargarFoto() {
  const id = ortos.value;
  etiquetas.clearLayers();
  capas.clear();
  selector.replaceChildren();
  seleccion('');
  corredor.clearLayers();
  coleccion = null;
  $('exportarEtiquetas').disabled = true;
  if (foto) mapa.removeLayer(foto);
  if (control) mapa.removeControl(control);
  foto = null;
  control = null;
  if (!id) return;
  const info = ortofotos.find((o) => o.id === id);
  $('metadatosAnotar').textContent = [info.fuente, info.licencia, info.fecha].filter(Boolean).join(' · ');
  const {bbox: [oeste, sur, este, norte]} = await api(`/api/ortofotos/${id}/extension`);
  if (ortos.value !== id) return;
  const bounds = [[sur, oeste], [norte, este]];
  foto = L.tileLayer(`/api/ortofotos/${id}/teselas/{z}/{x}/{y}.png`, {bounds, maxZoom: 24, noWrap: true}).addTo(mapa);
  mapa.fitBounds(bounds, {maxZoom: 22});
  control = new L.Control.Draw({
    draw: {polygon: {allowIntersection: false}, polyline: false, rectangle: false,
      circle: false, circlemarker: false, marker: false},
    edit: {featureGroup: etiquetas, remove: false},
  });
  mapa.addControl(control);
  await listarEtiquetas(id);
  estado('Ortofoto lista.');
}

function datosCapa(capa, propiedades = null) {
  return {
    ortofoto_id: ortos.value,
    clase: propiedades ? propiedades.clase : Number(clase.value),
    autor: propiedades ? propiedades.autor : ($('autorAnotar').value.trim() || null),
    geometria: capa.toGeoJSON(8).geometry,
  };
}

async function guardar(capa, id, propiedades) {
  const ortofotoId = ortos.value;
  const res = await api(`/api/anotaciones${id ? '/' + id : ''}`, id ? 'PUT' : 'POST', datosCapa(capa, propiedades));
  await listarEtiquetas(ortofotoId, res.id);
  estado('Polígono guardado.');
}

function mostrarError(e) { estado(e.message, true); }
ortos.onchange = () => cargarFoto().catch(mostrarError);
selector.onchange = () => seleccion(selector.value, true);
mapa.on(L.Draw.Event.CREATED, (e) => guardar(e.layer).catch(mostrarError));
mapa.on(L.Draw.Event.EDITED, async (e) => {
  const actual = ortos.value;
  try {
    const cambios = e.layers.getLayers().map((capa) => api(
      `/api/anotaciones/${capa.feature.id}`, 'PUT', datosCapa(capa, capa.feature.properties),
    ));
    await Promise.all(cambios);
    estado('Geometrías actualizadas.');
  } catch (err) {
    mostrarError(err);
  } finally {
    await listarEtiquetas(actual, selector.value).catch(mostrarError);
  }
});
$('guardarEtiqueta').onclick = () => guardar(capas.get(selector.value), selector.value).catch(mostrarError);
$('eliminarEtiqueta').onclick = async () => {
  if (!selector.value || !window.confirm('¿Eliminar este polígono?')) return;
  try {
    const id = ortos.value;
    await api(`/api/anotaciones/${selector.value}`, 'DELETE');
    await listarEtiquetas(id);
    estado('Polígono eliminado.');
  } catch (err) { mostrarError(err); }
};
$('exportarEtiquetas').onclick = () => {
  if (!coleccion) return;
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(coleccion)], {type: 'application/geo+json'}));
  a.download = `anotaciones-${ortos.value}.geojson`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
};
$('formCorredor').onsubmit = async (e) => {
  e.preventDefault();
  if (!ortos.value) return estado('Selecciona una ortofoto.', true);
  const id = ortos.value;
  try {
    estado('Cargando corredor…');
    const resultado = await api('/api/analyze', 'POST', {nombres: [$('vialidadAnotar').value.trim()]});
    if (ortos.value !== id) return;
    const vialidad = resultado.vialidades[0];
    const geometrias = (vialidad?.segmentos || []).map((s) => s.geometry).filter(Boolean);
    corredor.clearLayers();
    if (!geometrias.length) return estado(vialidad?.advertencias?.[0] || 'No se encontró el corredor.', true);
    corredor.addData({type: 'GeometryCollection', geometries: geometrias});
    estado('Corredor cartográfico superpuesto.');
  } catch (err) { mostrarError(err); }
};

api('/api/ortofotos').then((lista) => {
  ortofotos = lista;
  for (const o of lista) ortos.add(new Option([o.fuente, o.fecha].filter(Boolean).join(' · '), o.id));
}).catch(mostrarError);
