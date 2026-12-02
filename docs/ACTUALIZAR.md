# Instalar y actualizar PLATINUS (Docker)

Requisitos: Docker Desktop y git. La primera construcción descarga OSM de Sonora (varios minutos).

```sh
git clone <url-del-repo> platinus && cd platinus      # solo la primera vez
docker build -t platinus .
docker run -d --name platinus -p 8000:7860 -v platinus-datos:/datos platinus
```
Abrir <http://localhost:8000> (análisis) y <http://localhost:8000/mapa.html> (mapa de diagnóstico).

## Actualizar a la versión estable
```sh
git pull
docker build -t platinus .
docker rm -f platinus
docker run -d --name platinus -p 8000:7860 -v platinus-datos:/datos platinus
```
Los datos (ortofotos, resultados guardados por versión de motor, proyectos) viven en el volumen `platinus-datos`
(`/datos`) y sobreviven a las actualizaciones. Un motor nuevo guarda sus resultados aparte; el anterior se conserva
para compararlo en el mapa. No borre el volumen (`docker volume rm`) salvo que quiera empezar de cero.

Sin Docker: `pip install -e . && uvicorn platinus.api:app --port 8000`.
