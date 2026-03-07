FROM python:3.12-slim

WORKDIR /app

# Install Python dependencies (no playwright/scraper extras)
COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir uv && uv sync --frozen --no-dev

COPY . .

# Docker/Render: auto-detected as cloud, reads from Turso, no scraper
ENV FLASK_DEBUG=0

EXPOSE 8080

CMD ["uv", "run", "gunicorn", "app:app", "--bind", "0.0.0.0:8080", "--workers", "2", "--threads", "4", "--timeout", "30"]
