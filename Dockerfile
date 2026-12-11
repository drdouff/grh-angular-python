# Construction de l'interface Angular
FROM node:22-slim AS web
WORKDIR /w
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npx ng build

# Serveur Python
FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements-server.txt .
RUN pip install --no-cache-dir -r requirements-server.txt
COPY backend/app ./app
COPY backend/server.py .
COPY --from=web /w/dist/frontend/browser ./static
ENV GRH_DATA_DIR=/data GRH_SECURE_COOKIES=0
VOLUME /data
EXPOSE 8000
CMD ["python", "server.py", "--host", "0.0.0.0", "--port", "8000", "--no-browser"]
