# Publicación de PLATINUS (gratuita)

Recomendado: **Hugging Face Spaces (Docker, CPU gratuita)** — suficiente memoria para procesar ortofotos con rasterio.
1. Crear cuenta en huggingface.co → New Space → SDK **Docker** → visibilidad *Private* (datos de la empresa).
2. Subir el contenido de este repositorio (o conectar el repo de GitHub). El `Dockerfile` instala, descarga el extracto OSM de Sonora y
   construye el índice local; la app escucha en el puerto 7860.
3. Abrir la URL del Space. Las ortofotos subidas viven en el contenedor: en Spaces gratuitos **no son persistentes** (se pierden al reiniciar);
   para uso continuo activar almacenamiento persistente o usar un servidor propio.

Alternativa: cualquier servidor con Docker: `docker build -t platinus . && docker run -p 7860:7860 platinus`.

Estado: **probado** (2026-12-01): build multi-etapa en 41 s, `/api/health` OK, `/api/analyze` (Solidaridad + Kino) en 1.2 s con el índice interno, web 200.

## Acceso y datos persistentes (issue #45)
- **Contraseña**: en el Space, *Settings → Variables and secrets → New secret* `PLATINUS_PASSWORD` (y opcional `PLATINUS_SECRET`,
  cadena aleatoria larga para firmar sesiones estables entre reinicios). **Nunca** en el repo ni como variable pública.
  Sin `PLATINUS_PASSWORD` la autenticación queda desactivada. Con ella: pantalla `/login` (cookie HttpOnly, SameSite=Lax, Secure tras https),
  HTTP Basic para clientes de API (`curl -u x:CLAVE`), 10 intentos fallidos por IP cada 10 min, `/logout`. `/api/health` queda libre.
- **Docker propio**: `docker run -p 7860:7860 -e PLATINUS_PASSWORD=... -v platinus-data:/data -e PLATINUS_DATA_DIR=/data platinus`.
- **Almacenamiento persistente de HF**: se monta en `/data`; definir `PLATINUS_DATA_DIR=/data` (ortofotos, proyectos y anotaciones).
  El índice OSM permanece en la imagen (`data/indice_hermosillo.sqlite`).
- Límite de petición: 8 MB (513 MB en `/api/ortofotos`).
