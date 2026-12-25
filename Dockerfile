# syntax=docker/dockerfile:1
# Atlas's official image: a Self-hosted Atlas wherever Docker runs, its engine and Atlas's Chrome in
# one container (docs/adr/2026-12-03-a-self-hosted-atlas-runs-in-docker.md). The image holds no
# user data: the profile, its Vault key and token live in the volume at /data, so a new image
# keeps them. Built for linux/amd64 and linux/arm64; each base is pinned by its multi-arch digest.
#
#   docker run -d --name atlas --restart unless-stopped --cap-add=SYS_ADMIN --stop-timeout 120 \
#     -p 127.0.0.1:8700:8700 -v atlas-data:/data ghcr.io/esoteria-hq/atlas
#   docker exec atlas atlas connect

FROM ghcr.io/astral-sh/uv:0.11.2@sha256:c4f5de312ee66d46810635ffc5df34a1973ba753e7241ce3a08ef979ddd7bea5 AS uv

FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON=/usr/local/bin/python3.12 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_NO_PROGRESS=1
WORKDIR /opt/atlas
# The packages first, so a change to the code alone reuses them.
COPY pyproject.toml uv.lock .python-version ./
COPY cloud_computer/pyproject.toml cloud_computer/uv.lock cloud_computer/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --extra claude --no-install-project \
    && cd cloud_computer && uv sync --locked --no-dev --no-install-project
COPY . .
# The Agent SDK's wheel carries a copy of Claude Code Atlas never runs (pyproject.toml's `claude`
# extra): Atlas runs the user's own (claude_subscription.users_claude).
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --extra claude \
    && cd cloud_computer && uv sync --locked --no-dev \
    && rm -rf /opt/atlas/.venv/lib/python3.12/site-packages/claude_agent_sdk/_bundled \
    && cd /opt/atlas && python3 scripts/install_canvas_compiler.py --code /opt/atlas --with-playwright

FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS web-build
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates nodejs \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/atlas
COPY scripts/install-bun.mjs scripts/install-bun.mjs
RUN node scripts/install-bun.mjs /usr/local/bin
COPY desktop/bunfig.toml desktop/bun.lock desktop/package.json desktop/
RUN --mount=type=cache,target=/root/.bun/install/cache \
    cd desktop && bun install --frozen-lockfile --ignore-scripts
COPY desktop/brand-font.ts desktop/renderer-react.ts desktop/tsconfig*.json desktop/
COPY desktop/scripts/react-compiler-worker.mjs desktop/scripts/
COPY desktop/canvas desktop/canvas
COPY desktop/web desktop/web
COPY desktop/src desktop/src
# Others serve this image's pages themselves, which Satoshi's licence doesn't allow (brand-font.ts).
RUN cd desktop && export ATLAS_SATOSHI=off && bun run web:build && bun run canvas:build && chmod -R a+rX web/dist out/canvas

FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
LABEL org.opencontainers.image.title="Atlas" \
      org.opencontainers.image.description="A Self-hosted Atlas: its engine and its own Chrome, for the Atlas app to connect to" \
      org.opencontainers.image.source="https://github.com/esoteria-hq/atlas" \
      org.opencontainers.image.licenses="Apache-2.0"
# Chromium is Atlas's Chrome on both chips (Chrome for Testing has no ARM64 Linux build); git keeps
# the Rolodex; nodejs compiles Canvases (typescript, @types/react, csstype pinned from bun.lock);
# pulseaudio and pulseaudio-utils provide a virtual audio sink for headless Chrome; yt-dlp fetches
# web media alongside ffmpeg; tini is the first process, which reaps what Chrome leaves and passes
# on docker stop.
# No program keeps a setuid bit, so the capability Chrome's sandbox needs (--cap-add=SYS_ADMIN,
# which Docker gives only to root) stays out of reach of Atlas's user.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates chromium curl ffmpeg fonts-liberation git nodejs pulseaudio pulseaudio-utils tini yt-dlp \
    && rm -rf /var/lib/apt/lists/* \
    && find / -xdev -perm /6000 -type f -exec chmod a-s {} + \
    && useradd --uid 1000 --home-dir /data --no-create-home --shell /bin/bash atlas \
    && mkdir /data /documents \
    && chown atlas:atlas /data /documents \
    && chmod 700 /data /documents
COPY --from=build /opt/atlas /opt/atlas
COPY --from=web-build /opt/atlas/desktop/web/dist /opt/atlas/desktop/web/dist
COPY --from=web-build /opt/atlas/desktop/out/canvas/runtime.js /opt/atlas/desktop/out/canvas/runtime.js
# Atlas's user can't save bytecode here, so each process would compile what the image lacks again.
# Checked by the source's hash, never its date, so changed code is never run from old bytecode.
RUN python3.12 -m compileall -q -j 0 --invalidation-mode checked-hash \
    /usr/local/lib/python3.12 /opt/atlas/atlas /opt/atlas/cloud_computer/cloud_computer
RUN ln -s /opt/atlas/cloud_computer/.venv/bin/cloud-computer /usr/local/bin/cloud-computer \
    && ln -s /opt/atlas/scripts/docker/start.sh /usr/local/bin/atlas-start
# HOME is the volume too, so a Claude Code or Codex the user installs (~/.local/bin) and its sign-in
# stay with their data. The user's documents are a mount of their own at /documents: a mount inside
# the volume makes Docker create the folders above it as root, which Atlas's user can't write.
ENV HOME=/data \
    ATLAS_HOME=/data/atlas \
    ATLAS_IN_DOCKER=1 \
    ATLAS_DOCUMENTS=/documents \
    PATH=/opt/atlas/.venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/data/.local/bin \
    LANG=C.UTF-8 \
    PYTHONUNBUFFERED=1
USER atlas
WORKDIR /data
VOLUME ["/data"]
EXPOSE 8700
# Up once /health answers at all: without the token it is a 401.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
    CMD ["sh", "-c", "curl -s -o /dev/null -w '%{http_code}' \"http://127.0.0.1:${ENGINE_PORT:-8700}/health\" | grep -q '^[1-5]'"]
ENTRYPOINT ["/usr/bin/tini", "-g", "--"]
CMD ["atlas-start"]
