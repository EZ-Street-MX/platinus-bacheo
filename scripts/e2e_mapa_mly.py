"""Prueba e2e (Playwright/Chromium) de las capas de fotos de calle del mapa con datos SINTÉTICOS en un directorio temporal.

Uso: python -m scripts.e2e_mapa_mly [captura.png]   (requiere `playwright` de Node y Chromium preinstalado)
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


def sintetico(destino: Path) -> None:
    """Tramos de 50 m SINTÉTICOS sobre el eje de la calzada del motor 'anterior' (si existe); no son medidas reales."""
    from pyproj import Transformer
    from shapely.geometry import LineString, shape
    from shapely.ops import transform, unary_union

    d = destino / "resultados" / "mapillary"
    d.mkdir(parents=True)
    src = RAIZ / "data" / "resultados" / "anterior" / "periferico-sur.json"
    (destino / "resultados" / "anterior").mkdir()
    for ext in ("json", "meta"):
        (destino / "resultados" / "anterior" / f"periferico-sur.{ext}").write_bytes(src.with_suffix("." + ext).read_bytes())
    gc = json.loads(src.read_text())["vialidades"][0]["geometrias_categorias"]
    ida = Transformer.from_crs(4326, 32612, always_xy=True).transform
    vuelta = Transformer.from_crs(32612, 4326, always_xy=True).transform
    g = unary_union([transform(ida, shape(f["geometry"] if "features" in gc["medido"] else gc["medido"]))
                     for f in (gc["medido"].get("features") or [gc["medido"]]) if f])
    c = list(g.minimum_rotated_rectangle.exterior.coords)
    lados = sorted([(LineString([c[i], c[i + 1]]).length, c[i], c[i + 1]) for i in (0, 1)], reverse=True)
    _, p, q = lados[0]
    eje = LineString([p, q])
    feats = []
    for i in range(int(eje.length // 50)):
        tr = LineString([eje.interpolate(i * 50), eje.interpolate(i * 50 + 50)])
        con = i % 5 != 4  # uno de cada cinco sin foto reciente
        w = round(7.0 + 3.5 * ((i * 37) % 10) / 10, 1)
        pr = {"ancho_m": w if con else None, "ancho_min_m": w - 0.8, "ancho_max_m": w + 0.8,
              "fecha_mas_reciente": f"2024-0{1 + i % 9}-15" if con else None, "n_fotos": 3 + i % 6 if con else 0,
              "metodo": "imagen", "confianza": round(0.35 + 0.6 * ((i * 13) % 10) / 10, 2),
              "material": "asfalto" if con else None, "modo": "SINTÉTICO"}
        feats.append({"type": "Feature", "geometry": {"type": "LineString", "coordinates": [list(vuelta(*xy)) for xy in tr.coords]},
                      "properties": pr})
    (d / "periferico-sur.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}))


JS = """
const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch(); const p = await b.newPage({viewport: {width: 1100, height: 900}});
  const errs = []; p.on('pageerror', (e) => errs.push(String(e)));
  await p.route(/basemaps\\.cartocdn\\.com/, (r) => r.abort());
  await p.goto('http://127.0.0.1:%(puerto)d/mapa.html?via=Perif%%C3%%A9rico%%20Sur&a=anterior');
  await p.waitForSelector('#vias option', {state: 'attached'});
  await p.waitForFunction(() => document.getElementById('status').textContent === 'Listo');
  await p.check('#mlyAncho'); await p.check('#mlyCob');
  await p.waitForFunction(() => /tramos de 50/.test(document.getElementById('mlyInfo').textContent));
  const n = await p.locator('#mapA path.leaflet-interactive').count();
  const aviso = await p.textContent('#aviso');
  await p.uncheck('#mlyCob');
  await p.locator('#mapA path[stroke-width="6"]').nth(2).dispatchEvent('click');
  await p.check('#mlyCob');
  const pop = await p.textContent('.leaflet-popup-content');
  await p.waitForTimeout(1200);
  await p.screenshot({path: process.argv[2], clip: {x: 0, y: 0, width: 1100, height: 900}});
  console.log(JSON.stringify({n, aviso, pop, errs}));
  await b.close();
})();
"""


def main() -> int:
    png = sys.argv[1] if len(sys.argv) > 1 else "mapa_mly.png"
    with tempfile.TemporaryDirectory() as tmp:
        sintetico(Path(tmp))
        env = {**os.environ, "PLATINUS_DATA_DIR": tmp}
        srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "platinus.api:app", "--port", str(PUERTO), "--log-level", "error"],
                               cwd=RAIZ, env=env)
        try:
            time.sleep(4)
            js = Path(tmp) / "e2e.js"
            js.write_text(JS % {"puerto": PUERTO})
            env_n = {**os.environ, "NODE_PATH": "/opt/node22/lib/node_modules"}
            r = subprocess.run(["node", str(js), png], env=env_n, capture_output=True, text=True, timeout=90)
            print(r.stdout[-1500:], r.stderr[-800:])
            out = json.loads(r.stdout.strip().splitlines()[-1])
            assert out["n"] > 5 and not out["errs"], out
            assert "2010" in out["aviso"] and "SINTÉTICO" in out["aviso"], out
            assert "Ancho" in out["pop"] and "Diferencia" in out["pop"], out
            print("OK")
            return 0
        finally:
            srv.terminate()


if __name__ == "__main__":
    raise SystemExit(main())
