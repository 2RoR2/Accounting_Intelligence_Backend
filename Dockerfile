# Slim API image: FastAPI + in-process queue + CPU OCR. No Redis, Docling or PyTorch.
# Works on Render (Docker runtime), Cloud Run or a laptop. PORT is set by the host.
# python:3.12-slim, pinned by its multi-platform index digest (amd64 and arm64), so a rebuild starts from the same
# base. Keep it equal to PYTHON_SLIM_IMAGE in .github/workflows/ci-cd.yml; a test compares them (OPS-01).
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.lock .
RUN pip install --no-cache-dir --require-hashes -r requirements.lock

COPY . .

# storage exists and belongs to the app user, so a volume mounted there is writable (deploy/compose.yaml).
RUN useradd --create-home --uid 10001 app \
    && mkdir -p /app/storage \
    && chown -R app:app /app
USER app

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
