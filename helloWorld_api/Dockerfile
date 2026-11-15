# syntax=docker/dockerfile:1

# ---------------------------------------------------------------------------
# Build stage: resolve dependencies from uv.lock into /app/.venv
# ---------------------------------------------------------------------------
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app

# Dependencies first, so this layer is cached until pyproject/uv.lock change
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project


# ---------------------------------------------------------------------------
# Runtime stage: plain Python + the venv + the app code
# ---------------------------------------------------------------------------
FROM python:3.12-slim-bookworm

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    CURRENT_ENV=local \
    APP_ARGS="" \
    WEB_CONCURRENCY=1

# /app must be writable by the app user: operations.log and setup dirs are created in the cwd
RUN groupadd --system app && useradd --system --gid app --home-dir /app app \
    && mkdir -p /app && chown app:app /app

WORKDIR /app

COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app helloworld_api ./helloworld_api
COPY --chown=app:app configs ./configs

USER app

EXPOSE 9090

# Workers: WEB_CONCURRENCY (read natively by gunicorn). App options: APP_ARGS.
CMD ["gunicorn", "helloworld_api.app:main_gunicorn()", \
     "--worker-class", "uvicorn.workers.UvicornWorker", \
     "--bind", "0.0.0.0:9090", \
     "--timeout", "900", \
     "--access-logfile", "-"]
