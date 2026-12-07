# Utiliser une image Python légère et stable
FROM python:3.11-slim

# 1. Installer les dépendances système pour l'OCR et les PDF
RUN apt-get update && apt-get install -y \
    tesseract-ocr \
    tesseract-ocr-fra \
    poppler-utils \
    && rm -rf /var/lib/apt/lists/*

# 2. Définir le répertoire de travail
WORKDIR /app

# 3. Copier et installer les dépendances Python
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# 4. Copier le reste du code de l'application
COPY . .

# 5. Configuration du port et commande de démarrage
ENV PORT 10000
EXPOSE 10000

# ⚠️ IMPORTANT : Remplacez 'app' par le nom de votre fichier principal (sans le .py)
# Exemple : si votre fichier s'appelle server.py, écrivez 'server:app'
# Exemple : si votre fichier s'appelle main.py, écrivez 'main:app'
CMD gunicorn --bind 0.0.0.0:$PORT app:app
