# Context is the repository root. The build verifies a fresh set of public
# snapshots. Only the installed runtime and frozen reader reach the final image.
FROM debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0 AS base
RUN apt-get update && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*
ENV PYTHON_GIL=0 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH" HOME=/tmp XDG_CACHE_HOME=/tmp/cache
WORKDIR /app

FROM base AS build
COPY --from=ghcr.io/astral-sh/uv:0.10.8@sha256:88234bc9e09c2b2f6d176a3daf411419eb0370d450a08129257410de9cfafd2a /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends git
ENV UV_PYTHON_INSTALL_DIR=/opt/python UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy
COPY pyproject.toml uv.lock README.md ./
RUN uv python install 3.14t && uv sync --locked --no-install-project --python 3.14t --group dev
COPY src/ src/
COPY app/theme/assets/branding/ app/theme/assets/branding/
COPY config/pilots/bengal/*.yaml config/pilots/bengal/*.json config/pilots/bengal/release.py config/pilots/bengal/index.md config/pilots/bengal/
RUN uv sync --locked --group dev --no-editable --python 3.14t \
    && python config/pilots/bengal/release.py /app/site \
    && uv sync --locked --no-dev --no-editable --python 3.14t

FROM base
COPY --from=build /opt/python /opt/python
COPY --from=build /opt/venv /opt/venv
COPY --from=build /app/site /app/site
# The CLI writes a short-lived server record in .context. Only runtime state is writable.
RUN chmod -R a+rX /app/site && install -d -m 0750 -o 65532 -g 65532 /app/site/.docs-cache /app/site/.context
ENV FURA_MODE=preview FURA_SERVER_WORKERS=1 FURA_WORKERS=1
USER 65532:65532
EXPOSE 8000
CMD ["sh", "-c", "exec fura --app-root /app/site serve --preview --no-autodoc --host 0.0.0.0 --port \"${PORT:-8000}\" --workers 1"]
