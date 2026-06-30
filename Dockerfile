FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
# Store configuration inside the persistent data volume
ENV FCC_ENV_FILE=/app/data/.env

WORKDIR /app

# Install curl and uv
RUN apt-get update && apt-get install -y curl && rm -rf /var/lib/apt/lists/*
RUN curl -LsSf https://astral.sh/uv/install.sh | sh
ENV PATH="/root/.local/bin:$PATH"

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY . .

# Create directory for persistent data (mounted via volume)
RUN mkdir -p /app/data

EXPOSE 8082

CMD ["uv", "run", "fcc-server"]
