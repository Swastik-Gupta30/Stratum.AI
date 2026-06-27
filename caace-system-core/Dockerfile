# ---- Backend -------------------------------------------------------------
FROM python:3.12-slim

# Create a non‑root user (optional but nice)
ARG USERNAME=appuser
ARG UID=1000
ARG GID=1000
RUN addgroup --gid $GID $USERNAME && \
    adduser --uid $UID --gid $GID --disabled-password $USERNAME

WORKDIR /app

# 1️⃣ Copy only the requirements file first (helps Docker cache)
COPY requirements.txt .

# 2️⃣ Install Python dependencies
RUN python -m pip install --no-cache-dir -r requirements.txt

# 3️⃣ Copy the whole source tree (the context already *is* caace‑system‑core)
COPY . .

# Switch to non‑root user
USER $USERNAME

# 4️⃣ Pre-download FastEmbed models so Celery workers don't corrupt the cache downloading concurrently
RUN python -c "from fastembed.text.text_embedding import TextEmbedding; TextEmbedding()"

# Expose FastAPI port
EXPOSE 8000

# Run the API server
CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
