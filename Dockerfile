FROM python:3.12-slim

WORKDIR /app

# Install Python dependencies
COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir uv && uv sync --frozen --no-dev

# Install Chromium + all system dependencies via Playwright
RUN uv run playwright install --with-deps chromium

COPY . .

# SQLite database stored in /app/data for persistent volume
ENV DATABASE_PATH=/app/data/prices.db
ENV FLASK_DEBUG=0

EXPOSE 8080

CMD ["uv", "run", "gunicorn", "app:app", "--bind", "0.0.0.0:8080", "--workers", "1", "--threads", "4", "--timeout", "600"]
