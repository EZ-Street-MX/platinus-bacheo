'use strict';
// Capas de imagen para los mapas (Vía y Ciudad): base Carto / ortofoto INEGI 2010 / Sentinel-2 2025 + OAM 2020,
// deslizador de opacidad y fechas en la leyenda. Solo visualización; no interviene en mediciones.
const IMG_CAPAS = {
  inegi2010: {nombre: 'Ortofoto INEGI 2010 (1 m)', nativo: 17, atrib: 'INEGI, Ortofoto 2010, Libre Uso MX'},
  s2_2025: {nombre: 'Sentinel-2 2025 (10 m)', nativo: 14, atrib: 'Copernicus Sentinel-2 2025'},
  oam2020: {nombre: 'OAM 2020 (6.5 cm)', nativo: 20, atrib: 'OpenAerialMap CC-BY'},
};
let imgMeta = null;

function imgCargarMeta() {
  imgMeta = imgMeta || fetch('/api/mapa/imagen/capas').then(r => r.ok ? r.json() : {capas: []}).catch(() => ({capas: []}));
  return imgMeta;
}

function controlImagenes(mapa, carto) {
  const mk = (id, extra = {}) => L.tileLayer(`/api/mapa/imagen/${id}/{z}/{x}/{y}`, {
    maxZoom: 20, maxNativeZoom: IMG_CAPAS[id].nativo, attribution: IMG_CAPAS[id].atrib, ...extra});
  const inegi = mk('inegi2010'), s2 = mk('s2_2025'), oam = mk('oam2020', {zIndex: 5});
  const bases = {'Carto (mapa de calles)': carto, [IMG_CAPAS.inegi2010.nombre]: inegi, [IMG_CAPAS.s2_2025.nombre]: s2};
  const sup = {[IMG_CAPAS.oam2020.nombre + ' · solo donde hay escena']: oam};
  L.control.layers(bases, sup, {collapsed: true, position: 'topright'}).addTo(mapa);

  const Ctl = L.Control.extend({
    options: {position: 'bottomleft'},
    onAdd() {
      const d = L.DomUtil.create('div', 'leaflet-bar imgCtl');
      d.innerHTML = '<label class="small">Opacidad de la imagen <input type="range" min="0" max="100" value="100" ' +
        'aria-label="Opacidad de la imagen"></label><div class="small imgFechas" role="status"></div>';
      L.DomEvent.disableClickPropagation(d);
      return d;
    },
  });
  const ctl = new Ctl().addTo(mapa), caja = ctl.getContainer();
  const rango = caja.querySelector('input'), fechas = caja.querySelector('.imgFechas');
  const capas = {inegi2010: inegi, s2_2025: s2, oam2020: oam};
  const meta = {};
  const pintar = () => {
    const act = Object.keys(capas).filter(k => mapa.hasLayer(capas[k]));
    fechas.textContent = act.length ? act.map(k => `${IMG_CAPAS[k].nombre.split(' (')[0]}: ${(meta[k] || {}).fecha || '…'}`).join(' · ')
      : 'Mapa base Carto';
    caja.hidden = !act.length;
  };
  rango.addEventListener('input', () => Object.values(capas).forEach(l => l.setOpacity(rango.value / 100)));
  mapa.on('layeradd layerremove', e => { if (Object.values(capas).includes(e.layer)) pintar(); });
  pintar();
  imgCargarMeta().then(m => { (m.capas || []).forEach(c => { meta[c.id] = c; }); pintar(); });
}
