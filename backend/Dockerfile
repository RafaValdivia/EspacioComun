# API de EspacioComún: contenedor Docker con FastAPI y Uvicorn (tabla 15).
# Se construye desde la raíz del repositorio para incluir db/ (migraciones).
FROM python:3.15-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DB_SQL_DIR=/app/db
WORKDIR /app/backend
RUN useradd --create-home --uid 10001 espaciocomun
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY db /app/db
COPY backend /app/backend
RUN mkdir -p /datos/objetos && chown espaciocomun /datos/objetos

FROM base AS pruebas
COPY backend/requirements-dev.txt .
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY tests /app/tests
COPY pytest.ini /app/pytest.ini
USER espaciocomun

FROM base AS produccion
USER espaciocomun
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
