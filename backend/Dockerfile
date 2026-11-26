# Build context is the REPOSITORY ROOT (so the shared eval/ benchmark ships with the API):
#   docker build -f backend/Dockerfile .
# ---- base: runtime deps + spaCy model ----------------------------------------
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --upgrade pip setuptools && pip install -r requirements.txt
# Install the spaCy model directly via wheel URL to bypass the download resolver bug
RUN pip install https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl

# ---- dev: adds pytest/pip-audit, hot reload (used by docker-compose) ----------
FROM base AS dev
COPY backend/requirements-dev.txt .
RUN pip install -r requirements-dev.txt
COPY backend/ .
COPY eval/ /eval/
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

# ---- prod: default/last stage (used by Render) --------------------------------
FROM base AS prod
COPY backend/ .
COPY eval/ /eval/
RUN rm -rf tests && useradd --create-home --uid 10001 appuser && chown -R appuser /app
USER appuser
EXPOSE 8000
# Render injects $PORT; default to 8000 locally.
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
