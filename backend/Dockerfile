FROM python:3.12-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements.txt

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
