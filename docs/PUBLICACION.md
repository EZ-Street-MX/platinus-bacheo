# Publicación de PLATINUS (gratuita)

Recomendado: **Hugging Face Spaces (Docker, CPU gratuita)** — suficiente memoria para procesar ortofotos con rasterio.
1. Crear cuenta en huggingface.co → New Space → SDK **Docker** → visibilidad *Private* (datos de la empresa).
2. Subir el contenido de este repositorio (o conectar el repo de GitHub). El `Dockerfile` instala, descarga el extracto OSM de Sonora y
   construye el índice local; la app escucha en el puerto 7860.
3. Abrir la URL del Space. Las ortofotos subidas viven en el contenedor: en Spaces gratuitos **no son persistentes** (se pierden al reiniciar);
   para uso continuo activar almacenamiento persistente o usar un servidor propio.

Alternativa: cualquier servidor con Docker: `docker build -t platinus . && docker run -p 7860:7860 platinus`.

Estado: **probado** (2026-12-01): build multi-etapa en 41 s, `/api/health` OK, `/api/analyze` (Solidaridad + Kino) en 1.2 s con el índice interno, web 200.
