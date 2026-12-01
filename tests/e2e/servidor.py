"""Servidor de pruebas con índice OSM real y ortofoto, ambos sintéticos."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def main():
    with TemporaryDirectory(prefix="platinus-e2e-") as temp:
        os.environ["PLATINUS_DATA_DIR"] = temp
        os.environ["PLATINUS_INDICE_OSM"] = str(Path(temp) / "indice.sqlite")
        os.environ.pop("PLATINUS_PASSWORD", None)
        arrancar(Path(temp))


def arrancar(temp):
    import numpy as np
    import rasterio
    import uvicorn
    from fastapi.responses import FileResponse
    from rasterio.transform import from_origin

    from platinus import api, config, indice, overpass
    from tests.sintetico import X0, Y0, bulevar_con_camellon, way_geom

    respuesta = bulevar_con_camellon()
    for i, nombre in enumerate(("Avenida Acanto", "Calle Magnolio"), 1):
        y = Y0 + i * 50
        respuesta["elements"].append(way_geom(
            30 + i, [90 + i, 95 + i], [(X0, y), (X0 + 250, y)],
            highway="primary", name=nombre, width="6", surface="asphalt",
        ))
    with patch.object(overpass, "fetch", return_value=respuesta):
        indice.construir(config.BBOX_CIUDAD, config.RUTA_INDICE)
    archivo = temp / "sintetica.tif"
    bandas = np.full((3, 160, 1120), 100, dtype=np.uint8)
    bandas[:, :50, :] = np.array([48, 155, 60])[:, None, None]
    with rasterio.open(
        archivo, "w", driver="GTiff", crs=config.CRS_CALCULO, width=1120, height=160,
        count=3, dtype="uint8", transform=from_origin(X0 - 60, Y0 + 80, 1, 1),
    ) as dst:
        dst.write(bandas)
    # Montar la ruta de fixture delante del directorio estático, solo en esta instancia.
    app = api.app

    async def foto():
        return FileResponse(archivo)

    app.add_api_route("/__fixture/ortofoto", foto)
    app.routes.insert(0, app.routes.pop())
    uvicorn.run(app, host="127.0.0.1", port=8328)


if __name__ == "__main__":
    main()
