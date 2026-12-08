FROM python:3.11-slim

RUN apt-get update && apt-get install -y \
    tesseract-ocr \
    tesseract-ocr-fra \
    poppler-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PORT 10000
EXPOSE 10000

# ✅ 1 worker + 2 threads + max_requests=50 pour libérer la mémoire périodiquement
CMD gunicorn --bind 0.0.0.0:$PORT \
    --timeout 600 \
    --workers 1 \
    --threads 2 \
    --max-requests 50 \
    --max-requests-jitter 10 \
    --worker-class gthread \
    server:app
