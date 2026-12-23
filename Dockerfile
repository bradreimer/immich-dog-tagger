FROM ghcr.io/astral-sh/uv:0.11.32@sha256:df4cae8f3a96d175e2e5f992e597550000edbe78fdc2594d5cd8de1a217f504c AS uv


FROM python:3.14-slim@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76 AS builder

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

COPY --from=uv /uv /usr/local/bin/uv

# Install the locked dependencies before copying the source, so a code change reuses this layer.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project

COPY LICENSE ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable


FROM python:3.14-slim@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    libglib2.0-0 \
    libgl1 \
    libsm6 \
    libxext6 \
    libxrender1 \
    libxcb1 \
 && rm -rf /var/lib/apt/lists/*

# The entrypoint starts as root only to hand mounted directories to this user, then switches.
RUN useradd --uid 1000 --user-group --create-home app \
 && mkdir -p /app/state /app/cache /app/models /tmp/ultralytics/Ultralytics \
 && chown app:app /app/state /app/cache /app/models \
 && chmod -R 777 /tmp/ultralytics

COPY --from=builder /app/.venv /app/.venv
COPY LICENSE /app/LICENSE
COPY docker/entrypoint.sh /app/bin/docker-entrypoint
COPY docker/cli.sh /app/bin/immich-dog-tagger

ENV HOME=/home/app \
    PATH="/app/bin:/app/.venv/bin:${PATH}" \
    YOLO_CONFIG_DIR=/tmp/ultralytics

# Set for images built from an unreleased commit, so the app's version includes it (see
# immich_dog_tagger/version.py). Release images leave it empty.
ARG GIT_COMMIT=""
ENV GIT_COMMIT=${GIT_COMMIT}

EXPOSE 8000

ENTRYPOINT ["docker-entrypoint"]
CMD ["uvicorn", "immich_dog_tagger.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
