FROM python:3.12-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app
WORKDIR /app
# The font of the PDF report. It has the rupee sign.
RUN apt-get update && apt-get install -y --no-install-recommends fonts-inter && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements.txt
# The model that compares meanings is part of the image, so nothing is downloaded at run time.
ENV FASTEMBED_CACHE_PATH=/models
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5')" && chmod -R a+rX /models
ENV HF_HUB_OFFLINE=1

# Adds the test tools. Used by `docker compose run --rm test`.
FROM base AS test
COPY requirements-dev.txt .
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements-dev.txt
COPY . .
CMD ["sh", "-c", "ruff check . && ruff format --check . && mypy && pytest"]

FROM base
COPY . .
RUN useradd --system caace
USER caace
CMD ["uvicorn", "caace.api:app", "--host", "0.0.0.0", "--port", "8000"]
