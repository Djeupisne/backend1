# Utiliser une image Python légère et stable
FROM python:3.11-slim

# 1. Installer les dépendances système pour l'OCR (lecture des PDF scannés) et les PDF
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

# 5. Configuration du port (Render utilise le port 10000 par défaut)
ENV PORT 10000
EXPOSE 10000

# 6. Lancer l'application avec Gunicorn
# "server" correspond au nom de votre fichier server.py
# "app" correspond à la variable Flask dans votre code (app = Flask(__name__))
CMD gunicorn --bind 0.0.0.0:$PORT server:app
