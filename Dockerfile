FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    MALLOC_ARENA_MAX=2

# Dépendances OCR (pytesseract + pdf2image) pour les PDF scannés
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-fra \
    poppler-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PORT=10000
EXPOSE 10000

# ✅ workers 1 / threads 8 : les threads PARTAGENT la RAM (pas de multiplication)
# ❌ PAS de --max-requests : le recyclage tuait les threads ZIP/IA en plein vol
# ✅ exec : gunicorn reçoit SIGTERM directement → arrêt gracieux aux déploiements
# ✅ --worker-tmp-dir /dev/shm : heartbeat sur RAM, pas de faux timeouts disque
CMD ["sh", "-c", "exec gunicorn server:app --bind 0.0.0.0:${PORT:-10000} --worker-class gthread --workers 1 --threads 8 --timeout 300 --graceful-timeout 60 --keep-alive 5 --worker-tmp-dir /dev/shm --log-level info"]
