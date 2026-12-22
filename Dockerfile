# Imagen de la demo pública: Angular compilado + Django servido con gunicorn.

# --- 1) Build del frontend ---------------------------------------------------
FROM node:22-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npx ng build

# --- 2) Backend ---------------------------------------------------------------
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000 \
    DEBUG=False \
    DEMO_ONLY=True \
    FRONTEND_DIST=/app/frontend_dist

WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt

COPY backend/ ./
COPY --from=frontend /frontend/dist/frontend/browser /app/frontend_dist

# La base de datos de la tienda demo y los estáticos se generan al construir.
RUN SECRET_KEY=build-only python manage.py create_demo_db \
 && SECRET_KEY=build-only python manage.py collectstatic --noinput \
 && useradd --create-home app && chown -R app /app
USER app

EXPOSE 8000
CMD python manage.py migrate --noinput \
 && exec gunicorn backend.wsgi --bind 0.0.0.0:${PORT} --workers 1 --threads 4 --timeout 120 --access-logfile -
