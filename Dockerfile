# ArabLingo — one container: built frontend + FastAPI backend + Tesseract + CAMeL Tools models.
# Works locally (docker build / docker compose) and on Hugging Face Spaces (Docker SDK, app_port 8000).

# ---- build the frontend
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- backend + NLP models
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CAMELTOOLS_DATA=/opt/camel_tools HF_HOME=/tmp/hf-cache
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-ara tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app/backend
COPY backend/requirements.txt .
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

RUN mkdir -p /opt/camel_tools \
    && python -c "from camel_tools.data.catalogue import Catalogue; Catalogue.update_catalogue()" \
    && test -s /opt/camel_tools/catalogue.json

RUN for p in morphology-db-msa-r13 morphology-db-egy-r13 morphology-db-glf-01 morphology-db-lev-01 \
      disambig-mle-calima-msa-r13 disambig-mle-calima-egy-r13 disambig-bert-unfactored-msa \
      disambig-bert-unfactored-egy dialectid-model26; do camel_data -i "$p"; done

COPY backend/ ./
COPY --from=web /web/dist /app/frontend/dist
# run as a non-root user (uid 1000 — required by Hugging Face Spaces)
RUN useradd -m -u 1000 user && rm -f /app/backend/.env && chown -R user:user /app
USER user
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
