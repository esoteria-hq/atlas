# A Linux machine for the verify-atlas skill: the engine and the built desktop app under Xvfb.
# The repo is mounted at /repo; node_modules and the Python environment live in volumes, so the
# Mac's own (darwin) packages never mix with these. See infra/verify-linux/README.md.
FROM ubuntu:24.04@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    TZ=UTC

# Electron's runtime libraries, Xvfb, fonts, and the tools the driver calls (apt-packages.txt).
COPY apt-packages.txt /tmp/apt-packages.txt
RUN apt-get update -q \
    && grep -v '^#' /tmp/apt-packages.txt | xargs apt-get install -y -q --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

# ffmpeg turns `record`'s frames into a GIF and an mp4. Here, not in apt-packages.txt: CI's real-app
# job installs that list and never records.
RUN apt-get update -q \
    && apt-get install -y -q --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Node 24, as CI uses.
RUN curl -fsSL --proto =https --proto-redir =https https://deb.nodesource.com/setup_24.x | bash - \
    && apt-get install -y -q --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

# uv, with Python 3.12 (the repo's .python-version).
COPY --from=ghcr.io/astral-sh/uv:0.11.2@sha256:c4f5de312ee66d46810635ffc5df34a1973ba753e7241ce3a08ef979ddd7bea5 /uv /uvx /usr/local/bin/
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_INSTALL_DIR=/opt/python \
    UV_LINK_MODE=copy
RUN uv python install 3.12

# The virtual screen the app's window opens on, kept up until nobody uses the container (keeper.sh).
# Electron needs --no-sandbox as root in a container; the driver adds it on Linux.
ENV DISPLAY=:99
COPY keeper.sh /usr/local/bin/atlas-verify-keeper
COPY hand-back.sh /usr/local/bin/atlas-verify-hand-back
WORKDIR /repo
CMD ["atlas-verify-keeper"]
