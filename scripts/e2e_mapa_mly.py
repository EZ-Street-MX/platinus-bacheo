"""Prueba e2e (Playwright/Chromium) de la interfaz del mapa con datos SINTÉTICOS en un directorio temporal.

Uso: python -m scripts.e2e_mapa_mly [carpeta_capturas]  (requiere `playwright` de Node y Chromium)
Escribe mapa_final_escritorio.png y mapa_final_movil.png (factor de escala 1) en la carpeta.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PUERTO = 8765
NOMBRE = "Boulevard Prueba"
X0, Y0, DX = -110.99, 29.09, 0.0006  # 6 tramos de ~58 m sobre un eje E-O sintético


def _poligono(x0: float, x1: float, y0: float, y1: float) -> dict:
    return {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}


def sintetico(destino: Path) -> None:
    """Resultado del motor (2010) y tramos de fotos (2023+) SINTÉTICOS sobre un eje recto (no reales)."""
    meta = {
        c: {"modo": "SINTÉTICO", "fuente": "prueba sintética", "fecha": "2010-08-01"}
        for c in ("medido", "inferido", "estimado", "incierto", "excluido")
    }
    xf = X0 + 6 * DX
    inc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": _poligono(X0, X0 + DX, Y0 + 0.0001, Y0 + 0.0002),
                "properties": {"causa": "sombra", "metodos": ["u-net", "sam2"], "confianza": 0.4},
            }
        ],
    }
    gc = {
        "medido": _poligono(X0, xf, Y0 - 0.00005, Y0 + 0.00005),
        "inferido": _poligono(xf, xf + DX, Y0 - 0.00005, Y0 + 0.00005),
        "incierto": inc,
        "excluido": _poligono(X0, xf, Y0 + 0.0003, Y0 + 0.0004),
    }
    v = {
        "m2_por_categoria": {"medido": 5200.0, "inferido": 310.5, "estimado": 0.0, "incierto": 140.0},
        "excluido_m2": 90.0,
        "categorias_meta": meta,
        "advertencias": ["resultado sintético de prueba"],
        "geometrias_categorias": gc,
    }
    carpeta = destino / "resultados" / "anterior"
    carpeta.mkdir(parents=True)
    (carpeta / "boulevard-prueba.json").write_text(json.dumps({"vialidades": [v]}))
    (carpeta / "boulevard-prueba.meta").write_text(json.dumps({"nombre": NOMBRE}))
    d = destino / "resultados" / "mapillary"
    d.mkdir(parents=True)
    feats = []
    for i in range(6):
        con = i % 3 != 2
        w = round(7.0 + 0.6 * i, 1)
        pr = {
            "ancho_m": w if con else None,
            "ancho_min_m": w - 0.8,
            "ancho_max_m": w + 0.8,
            "fecha_mas_reciente": f"2024-0{1 + i}-15" if con else None,
            "n_fotos": 3 + i if con else 0,
            "metodo": "imagen",
            "confianza": 0.4 + 0.1 * i,
            "modo": "SINTÉTICO",
        }
        g = {"type": "LineString", "coordinates": [[X0 + i * DX, Y0], [X0 + (i + 1) * DX, Y0]]}
        feats.append({"type": "Feature", "geometry": g, "properties": pr})
    fc = {"type": "FeatureCollection", "features": feats}
    (d / "boulevard-prueba.geojson").write_text(json.dumps(fc))
    (d / "boulevard-prueba_cobertura.geojson").write_text(json.dumps(fc))


JS = r"""
const { chromium } = require('playwright');
const [puerto, dir] = [process.argv[2], process.argv[3]];
const base = 'http://127.0.0.1:' + puerto;
(async () => {
  const b = await chromium.launch(); const out = {errs: []};
  const nueva = async (w, h) => {
    const c = await b.newContext({viewport: {width: w, height: h}, deviceScaleFactor: 1,
      acceptDownloads: true});
    const p = await c.newPage();
    p.on('pageerror', (e) => out.errs.push(String(e)));
    await p.route(/basemaps\.cartocdn\.com/, (r) => r.abort());
    return p;
  };
  const listo = (p) => p.waitForFunction(
    () => /Listo|Sin resultado/.test(document.getElementById('status').textContent));
  let p = await nueva(1100, 800);
  await p.goto(base + '/mapa.html');
  await p.waitForFunction(() => document.getElementById('motorA').options.length > 0);
  await p.fill('#via', 'prueb');
  out.sug = await p.locator('#sug li').allTextContents();
  await p.click('#sug li:first-child'); await listo(p);
  await p.waitForSelector('#resumen table');
  out.resumen = await p.textContent('#resumen');
  out.aviso = await p.textContent('#aviso');
  out.n = await p.locator('#mapA path.leaflet-interactive').count();
  await p.locator('#mapA path[stroke="#8a8f98"]').first().dispatchEvent('click');
  await p.waitForTimeout(800);
  await p.screenshot({path: dir + '/mapa_final_escritorio.png'});
  out.diag = await p.textContent('#diag');
  await p.locator('#mapA path[stroke-width="6"]').nth(1).dispatchEvent('click');
  out.pop = await p.textContent('.leaflet-popup-content');
  const [dl] = await Promise.all([p.waitForEvent('download'), p.click('#expKml')]);
  out.kml = (await dl.suggestedFilename());
  await p.fill('#via', 'kino'); await p.keyboard.press('Enter'); await listo(p);
  out.sinDatos = await p.textContent('#resumen');
  await p.click('#tabCiudad'); await p.waitForSelector('#ciudadTabla tbody tr');
  out.filas = await p.locator('#ciudadTabla tbody tr').count();
  await p.click('#ciudadTabla th[data-c="via"]'); await p.click('#ciudadTabla th[data-c="via"]');
  out.orden = await p.locator('#ciudadTabla tbody tr td a').first().textContent();
  await p.click('#ciudadTabla a[data-via="Boulevard Prueba"]'); await listo(p);
  out.volvio = await p.textContent('#resumen h2');
  const m = await nueva(375, 740);
  const q = encodeURIComponent('Boulevard Prueba');
  await m.goto(base + '/mapa.html?via=' + q + '&a=anterior'); await listo(m);
  await m.waitForTimeout(800);
  await m.screenshot({path: dir + '/mapa_final_movil.png'});
  out.anchoMovil = await m.evaluate(() => document.documentElement.scrollWidth);
  await m.click('#tabCiudad'); await m.waitForSelector('#ciudadTabla tbody tr');
  out.anchoCiudadMovil = await m.evaluate(() => document.documentElement.scrollWidth);
  console.log(JSON.stringify(out));
  await b.close();
})();
"""


def main() -> int:
    carpeta = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    carpeta.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        sintetico(Path(tmp))
        env = {**os.environ, "PLATINUS_DATA_DIR": tmp}
        cmd = [
            sys.executable,
            "-m",
            "uvicorn",
            "platinus.api:app",
            "--port",
            str(PUERTO),
            "--log-level",
            "error",
        ]
        srv = subprocess.Popen(cmd, cwd=RAIZ, env=env)
        try:
            time.sleep(4)
            js = Path(tmp) / "e2e.js"
            js.write_text(JS)
            env_n = {**os.environ, "NODE_PATH": "/opt/node22/lib/node_modules"}
            r = subprocess.run(
                ["node", str(js), str(PUERTO), str(carpeta)],
                env=env_n,
                capture_output=True,
                text=True,
                timeout=120,
            )
            print(r.stdout[-2500:], r.stderr[-800:])
            o = json.loads(r.stdout.strip().splitlines()[-1])
            assert not o["errs"] and o["n"] > 5, o
            assert any("Boulevard Prueba" in s for s in o["sug"]), o["sug"]
            assert (
                "2010-08-01" in o["resumen"] and "Cobertura" in o["resumen"] and "Medido" in o["resumen"]
            ), o["resumen"]
            assert "2010" in o["aviso"] and "SINTÉTICOS" in o["aviso"], o["aviso"]
            assert "sombra" in o["diag"] and "Ancho" in o["pop"] and "Diferencia" in o["pop"], o
            assert o["kml"].endswith(".kml") and "Sin resultado" in o["sinDatos"], o
            assert o["filas"] >= 51 and o["volvio"] == NOMBRE, o
            assert o["anchoMovil"] <= 375 and o["anchoCiudadMovil"] <= 375, o
            print("OK")
            return 0
        finally:
            srv.terminate()


if __name__ == "__main__":
    raise SystemExit(main())
