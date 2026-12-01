'use strict';

const $ = (id) => document.getElementById(id);
const fmt = (n) => Number.isFinite(n) ? n.toLocaleString('es-MX', {maximumFractionDigits: 2}) : '—';
const map = L.map('map').setView([29.09, -110.96], 11);
L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png',
  {attribution: '© OpenStreetMap contributors · CARTO', maxZoom: 20}).addTo(map);
const zonaCapa = L.geoJSON(null, {style: {color: '#284985', fillOpacity: .08}}).addTo(map);
const imagenCapa = L.geoJSON(null, {style: {color: '#178968', fillColor: '#42cba3', fillOpacity: .44}}).addTo(map);
let zona = null, resultado = null, pagina = 0, herramienta = null;
const clave = 'platinus:ciudad:trabajo';
const columnas = ['Nombre o clase', 'Ejes (m)', 'Rodamiento modelado (m²)', 'Pavimento etiquetado OSM (m²)',
  'Sin confirmar (m²)', 'Asfalto medido (m²)'];

for (const clase of ['troncal', 'primaria', 'secundaria', 'terciaria', 'residencial']) {
  $('claseCiudad').add(new Option(clase, clase));
}

async function api(path, datos) {
  const r = await fetch(path, datos ? {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(datos)} : {});
  const cuerpo = await r.json();
  if (!r.ok) throw new Error(typeof cuerpo.detail === 'string' ? cuerpo.detail : 'Consulta inválida');
  return cuerpo;
}

function tabla(id, filas) {
  const t = document.createElement('table');
  const cabeza = t.createTHead().insertRow();
  for (const nombre of columnas) {
    const th = document.createElement('th');
    th.scope = 'col';
    th.textContent = nombre;
    cabeza.append(th);
  }
  const cuerpo = t.createTBody();
  for (const fila of filas) {
    const tr = cuerpo.insertRow();
    for (const dato of [fila.nombre || fila.clase, ...[
      'longitud_ejes_m','rodamiento_modelado_m2','pavimento_confirmado_osm_m2','no_confirmado_m2','medido_asfalto_m2',
    ].map(k => fmt(fila[k]))]) tr.insertCell().textContent = dato;
  }
  $(id).replaceChildren(t);
}

function detalle() {
  const orden = $('ordenCiudad').value;
  const filas = [...resultado.vialidades].sort((a, b) => orden === 'nombre' ? a.nombre.localeCompare(b.nombre)
    : (b[orden] ?? -1) - (a[orden] ?? -1));
  tabla('tablaCiudad', filas.slice(pagina * 100, (pagina + 1) * 100));
  $('prevCiudad').disabled = pagina === 0;
  $('nextCiudad').disabled = (pagina + 1) * 100 >= filas.length;
}

async function catalogo() {
  try {
    const clase = $('claseCiudad').value;
    const datos = await api('/api/ciudad/catalogo?limite=1' + (clase ? '&clase=' + clase : ''));
    $('catalogoCiudad').textContent = `${fmt(datos.total)} vialidades nombradas · OSM ${datos.snapshot.fecha_snapshot || 'sin fecha'}`;
  } catch (e) { $('catalogoCiudad').textContent = e.message; }
}

async function seguir(id) {
  $('runCiudad').disabled = true;
  $('progresoCiudad').hidden = false;
  try {
    let d;
    do {
      d = await api('/api/ciudad/estimar/' + id);
      $('progresoCiudad').max = Math.max(d.total, 1);
      $('progresoCiudad').value = d.completadas;
      $('estadoCiudad').textContent = `${d.completadas} de ${d.total} lotes de hasta 50 vías`;
      if (d.estado === 'en_curso') await new Promise(r => setTimeout(r, 800));
    } while (d.estado === 'en_curso');
    if (d.estado !== 'completo') throw new Error(d.error || 'Cálculo interrumpido');
    resultado = d.resultado;
    const total = resultado.totales.at(-1);
    const pct = total.rodamiento_modelado_m2 ? 100 * total.modelo_en_huella_imagen_m2 / total.rodamiento_modelado_m2 : 0;
    $('estadoCiudad').textContent = `${fmt(total.vialidades)} vialidades calculadas${resultado.fallos_lote.length ? ' · algunos lotes fallaron' : ''}.`;
    $('huellaCiudad').textContent = `Huella de imagen sobre ${fmt(pct)} % del rodamiento modelado; ${fmt(total.vialidades_medidas)} vialidades con alguna medición.`;
    $('excelCiudad').href = '/api/ciudad/estimar/' + id + '/xlsx';
    $('excelCiudad').hidden = $('resumenCiudad').hidden = $('detalleCiudad').hidden = false;
    imagenCapa.clearLayers();
    imagenCapa.addData({type:'GeometryCollection', geometries:resultado.huellas_imagen.filter(Boolean)});
    tabla('totalesCiudad', resultado.totales);
    pagina = 0;
    detalle();
  } catch (e) { $('estadoCiudad').textContent = e.message + '. Puedes volver a calcular y reutilizar lotes guardados.'; }
  finally { $('runCiudad').disabled = false; $('progresoCiudad').hidden = true; }
}

$('runCiudad').onclick = async () => {
  $('runCiudad').disabled = true;
  try {
    const c = $('claseCiudad').value;
    const d = await api('/api/ciudad/estimar', {clases: c ? [c] : null, zona});
    try { sessionStorage.setItem(clave, d.id); } catch {}
    await seguir(d.id);
  } catch (e) { $('estadoCiudad').textContent = e.message; }
  finally { $('runCiudad').disabled = false; }
};
$('zonaCiudad').onclick = () => {
  herramienta?.disable();
  herramienta = new L.Draw.Polygon(map, {allowIntersection: false});
  herramienta.enable();
};
map.on('draw:created', e => {
  zona = e.layer.toGeoJSON().geometry;
  zonaCapa.clearLayers().addData(zona);
});
$('borrarZona').onclick = () => { zona = null; zonaCapa.clearLayers(); };
$('prevCiudad').onclick = () => { pagina--; detalle(); };
$('nextCiudad').onclick = () => { pagina++; detalle(); };
$('ordenCiudad').onchange = () => { pagina = 0; detalle(); };
$('claseCiudad').onchange = catalogo;
catalogo();
try { const id = sessionStorage.getItem(clave); if (id) seguir(id); } catch {}
