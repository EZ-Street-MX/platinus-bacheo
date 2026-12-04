# Etapa 1: índice local de vialidades (OSM, ODbL). Imagen completa: incluye libexpat para osmium.
FROM python:3.12 AS indice
WORKDIR /app
COPY pyproject.toml ./
COPY platinus ./platinus
COPY scripts ./scripts
RUN pip install --no-cache-dir . "osmium>=4"
ARG OSM_PBF_URL=https://download.openstreetmap.fr/extracts/north-america/mexico/sonora-latest.osm.pbf
RUN python -c "import urllib.request,sys; urllib.request.urlretrieve(sys.argv[1], '/tmp/region.osm.pbf')" "$OSM_PBF_URL" \
    && python -m scripts.build_index --pbf /tmp/region.osm.pbf && rm /tmp/region.osm.pbf

# Etapa 2: aplicación (ligera, sin osmium). La app no depende de Overpass para localizar vialidades.
FROM python:3.12-slim
WORKDIR /app
# rasterio necesita libexpat, ausente en la imagen slim
RUN apt-get update && apt-get install -y --no-install-recommends libexpat1 && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml ./
COPY platinus ./platinus
COPY web ./web
# Tablas de docs/evaluacion que lee el mapa (mapa_resumen.csv, mapillary_cobertura.csv)
COPY docs/evaluacion ./docs/evaluacion
ENV PLATINUS_EVAL_DIR=/app/docs/evaluacion
RUN pip install --no-cache-dir .
COPY --from=indice /app/data/indice_hermosillo.sqlite ./data/indice_hermosillo.sqlite
# Datos mutables (ortofotos, resultados del mapa, proyectos) en /datos: montar un volumen para conservarlos al actualizar.
ENV PLATINUS_DATA_DIR=/datos
RUN useradd -m app && mkdir -p .cache /datos/ortofotos && chown -R app .cache /datos
VOLUME /datos
USER app
ENV PORT=7860
EXPOSE 7860
CMD ["sh", "-c", "uvicorn platinus.api:app --host 0.0.0.0 --port ${PORT}"]
