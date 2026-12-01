FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY platinus ./platinus
COPY web ./web
RUN pip install --no-cache-dir . && useradd -m app && mkdir -p .cache && chown app .cache
USER app
ENV PORT=8000
EXPOSE 8000
CMD ["sh", "-c", "uvicorn platinus.api:app --host 0.0.0.0 --port ${PORT}"]
