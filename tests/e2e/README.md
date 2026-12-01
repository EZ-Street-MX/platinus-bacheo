# Pruebas de extremo a extremo

Desde la raíz, con Python y Node instalados:

```sh
pip install -e .
npm --prefix tests/e2e ci
cd tests/e2e
npx playwright install chromium
npm test
```

La suite levanta Uvicorn con un índice SQLite y un GeoTIFF sintéticos. Los tests interceptan las bibliotecas
de mapa para servirlas desde npm y bloquean las peticiones de teselas remotas. Usa almacenamiento temporal.
Para probar con un Chromium local, define `PLATINUS_CHROMIUM` con la ruta del ejecutable.
