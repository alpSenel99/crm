FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH=/app \
    LANG=C.UTF-8

COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /usr/local/bin/uv

WORKDIR /app

# Geliştirmede test araçları da kurulur; canlı imaj INSTALL_DEV=false ile yalnızca çalışma bağımlılıklarını alır.
ARG INSTALL_DEV=true
COPY pyproject.toml uv.lock* ./
RUN if [ "$INSTALL_DEV" = "true" ]; then uv sync --no-install-project --extra dev; else uv sync --no-install-project; fi

COPY . .

# Canlıda süreçler root olmayan "app" kullanıcısıyla çalışır (compose: user: app). Medya klasörü ona ait.
RUN groupadd --system app && useradd --system --gid app --home /app app     && mkdir -p /app/media && chown -R app:app /app/media

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
