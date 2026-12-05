# A Linux machine for the verify-atlas skill: the engine and the built desktop app under Xvfb.
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    TZ=UTC

COPY apt-packages.txt /tmp/apt-packages.txt
RUN apt-get update -q \
    && grep -v '^#' /tmp/apt-packages.txt | xargs apt-get install -y -q --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

RUN apt-get update -q \
    && apt-get install -y -q --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL https://deb.nodesource.com/setup_24.x | bash - \
    && apt-get install -y -q --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.11.2 /uv /uvx /usr/local/bin/
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_INSTALL_DIR=/opt/python \
    UV_LINK_MODE=copy
RUN uv python install 3.12

# Electron needs --no-sandbox as root in a container; the driver adds it on Linux.
ENV DISPLAY=:99
COPY keeper.sh /usr/local/bin/atlas-verify-keeper
COPY hand-back.sh /usr/local/bin/atlas-verify-hand-back
WORKDIR /repo
CMD ["atlas-verify-keeper"]
