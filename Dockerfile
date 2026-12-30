# syntax=docker/dockerfile:1
# Single AIO appliance image — all apps run as supervised processes inside this container.

# Vue dist is JS/CSS. Build it on the builder CPU, not under QEMU, or
# `npm ci` on linux/arm64 hangs for a long time on GitHub-hosted amd64 runners.
FROM --platform=$BUILDPLATFORM node:22-alpine AS frontend
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
COPY logo-aio-media-manager.png ./public/logo-aio-media-manager.png
RUN npm run build

FROM node:22-trixie-slim AS nodebin
# Catalog installers need npm; replace Node's bundled npm with a patched release.
RUN npm install --global --no-audit --no-fund npm@11.21.3

FROM eclipse-temurin:25-jre-noble AS jre

FROM python:3.13-slim-trixie AS py313
RUN python -m pip install --no-cache-dir --upgrade pip==26.3

# Export the locked runtime dependencies so Poetry stays out of the final image.
FROM --platform=$BUILDPLATFORM python:3.14-slim-trixie AS pyreqs
WORKDIR /src
COPY pyproject.toml poetry.lock ./
RUN python -m pip install --no-cache-dir poetry poetry-plugin-export \
    && poetry export --only main --format requirements.txt --output /requirements.txt

# Userspace WireGuard for NAS kernels that have no wireguard module (typical on Synology).
# wg-quick falls back to this binary when `ip link add type wireguard` fails (exit 127 otherwise).
FROM --platform=$BUILDPLATFORM golang:1.27.5-bookworm AS wggo
ARG TARGETOS
ARG TARGETARCH
WORKDIR /src
# Override the tagged release's vulnerable x/net and transitive x/crypto.
RUN git -c advice.detachedHead=false clone --depth 1 --branch 0.0.20250522 https://github.com/WireGuard/wireguard-go.git . \
    && go get golang.org/x/net@v0.62.0 \
    && CGO_ENABLED=0 GOOS=${TARGETOS:-linux} GOARCH=${TARGETARCH:-amd64} \
        go build -trimpath -ldflags="-s -w" -o /wireguard-go .

FROM python:3.14-slim-trixie
ARG TARGETARCH
ARG AMM_VERSION=0.4.1
ARG AMM_GIT_SHA=
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive \
    AMM_CONFIG_DIR=/config \
    AMM_DOWNLOAD_DIR=/data/downloads \
    AMM_MEDIA_DIR=/data/media \
    AMM_API_HOST=0.0.0.0 \
    AMM_API_PORT=8080 \
    JAVA_HOME=/opt/java \
    AMM_CHILD_PYTHON=/usr/local/bin/python3.13 \
    AMM_VERSION=${AMM_VERSION} \
    AMM_GIT_SHA=${AMM_GIT_SHA} \
    PATH="/opt/java/bin:${PATH}" \
    WG_QUICK_USERSPACE_IMPLEMENTATION=/usr/bin/wireguard-go

COPY --from=jre /opt/java/openjdk /opt/java
COPY --from=py313 /usr/local /opt/python3.13
COPY --from=nodebin /usr/local/bin/node /usr/local/bin/node
COPY --from=nodebin /usr/local/lib/node_modules /usr/local/lib/node_modules
COPY --from=wggo /wireguard-go /usr/bin/wireguard-go

RUN printf '%s\n' \
        '#!/bin/sh' \
        'export LD_LIBRARY_PATH=/opt/python3.13/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}' \
        'exec /opt/python3.13/bin/python3.13 "$@"' \
        > /usr/local/bin/python3.13 \
    && chmod +x /usr/local/bin/python3.13

# Host packages vs catalog (both linux/amd64 and linux/arm64 unless noted):
#   *Arr/.NET (Sonarr, Radarr, Lidarr, Prowlarr, NeutArr, Recyclarr):
#     libicu*, libssl3t64, libgssapi-krb5-2, zlib1g, libsqlite3-0, sqlite3
#   SABnzbd / NZBGet: unrar (non-free RAR 5), par2cmdline-turbo, p7zip-full, python3.13, build-essential
#   Bazarr / NeutArr (venv wheels): libxml2, libxslt1.1, libjpeg62-turbo,
#     libncurses6, python3.13, python3-dev, build-essential
#   Shelfmark: manager Python 3.14 (upstream requires >=3.14), python3-dev, build-essential
#   Jellyfin: jellyfin-ffmpeg7 (bundled iHD/VAAPI; see next RUN), libfontconfig1,
#     nginx-light (localhost CF origin: CF-Connecting-IP → X-Forwarded-For)
#   Plex / tools: jellyfin-ffmpeg's ffmpeg/ffprobe linked onto PATH (Plex ships its own transcoder)
#   Seerr: Node 22 (copied from nodebin)
#   Grimmory: JRE 25 (copied from jre), mariadb-server
#   Flaresolverr (x86_64 / amd64 image only): chromium, xvfb, fonts-liberation
#   Recyclarr: git (clones TRaSH Guides on sync)
#   VPN: iproute2, openvpn, wireguard-tools, iptables, wireguard-go (userspace fallback)
# Catalog app installs use GitHub zipballs/releases; Recyclarr still shells out to git.
# Install libzstd1 explicitly so the base image copy picks up DSA-6657-1.
# Official `unrar` lives in Debian non-free; unrar-free reports version 0.00 to SABnzbd.
RUN if [ -f /etc/apt/sources.list.d/debian.sources ]; then \
        sed -i 's/Components: main/Components: main contrib non-free non-free-firmware/' /etc/apt/sources.list.d/debian.sources; \
    else \
        echo "deb http://deb.debian.org/debian trixie non-free non-free-firmware" > /etc/apt/sources.list.d/non-free.list; \
    fi \
    && apt-get update \
    && ICU_PKG=$(apt-cache search --names-only '^libicu[0-9]+$' | awk '{print $1}' | sort -V | tail -1) \
    && EXTRA="" \
    && if [ "${TARGETARCH:-amd64}" = "amd64" ]; then \
         EXTRA="fonts-liberation chromium xvfb"; \
       fi \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        git \
        iproute2 \
        util-linux \
        acl \
        openvpn \
        wireguard-tools \
        iptables \
        libssl3t64 \
        libgssapi-krb5-2 \
        zlib1g \
        libzstd1 \
        libsqlite3-0 \
        sqlite3 \
        libxml2 \
        libxslt1.1 \
        libjpeg62-turbo \
        libncurses6 \
        libfontconfig1 \
        nginx-light \
        mariadb-server \
        unrar \
        p7zip-full \
        build-essential \
        python3-dev \
        ${ICU_PKG} \
        ${EXTRA} \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' libzstd1)" ge '1.5.7+dfsg-1+deb13u1' \
    && rm -rf /var/lib/apt/lists/* \
    && ln -sf /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -sf /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && ln -sf /usr/local/lib/node_modules/corepack/dist/corepack.js /usr/local/bin/corepack \
    && corepack enable \
    && chmod +x /usr/bin/wireguard-go \
    && groupadd -g 910 ammvpn \
    && useradd -u 910 -g 910 -M -d /tmp/ammvpn -s /usr/sbin/nologin ammvpn \
    && mkdir -p /tmp/ammvpn \
    && chown 910:910 /tmp/ammvpn

# jellyfin-ffmpeg ships its own libva + iHD/i965/radeonsi dri drivers (needed for Intel Arc QSV).
# It is the only ffmpeg in the image: ffmpeg/ffprobe on PATH link to it, so Debian's ffmpeg
# and its libav* libraries (a second, unused copy) stay out. Both amd64 and arm64.
ENV JELLYFIN_FFMPEG=/usr/lib/jellyfin-ffmpeg/ffmpeg
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends gnupg; \
    mkdir -p /etc/apt/keyrings; \
    curl -fsSL https://repo.jellyfin.org/jellyfin_team.gpg.key \
      | gpg --dearmor -o /etc/apt/keyrings/jellyfin.gpg; \
    printf '%s\n' \
      'Types: deb' \
      'URIs: https://repo.jellyfin.org/debian' \
      'Suites: trixie' \
      'Components: main' \
      "Architectures: ${TARGETARCH:-amd64}" \
      'Signed-By: /etc/apt/keyrings/jellyfin.gpg' \
      > /etc/apt/sources.list.d/jellyfin.sources; \
    apt-get update; \
    apt-get install -y --no-install-recommends jellyfin-ffmpeg7; \
    test -x /usr/lib/jellyfin-ffmpeg/ffmpeg; \
    test -x /usr/lib/jellyfin-ffmpeg/ffprobe; \
    ln -sf /usr/lib/jellyfin-ffmpeg/ffmpeg /usr/local/bin/ffmpeg; \
    ln -sf /usr/lib/jellyfin-ffmpeg/ffprobe /usr/local/bin/ffprobe; \
    ffmpeg -hide_banner -version >/dev/null; \
    ffprobe -hide_banner -version >/dev/null; \
    if dpkg -s ffmpeg >/dev/null 2>&1; then echo 'Debian ffmpeg must not be installed' >&2; exit 1; fi; \
    if [ "${TARGETARCH:-amd64}" = "amd64" ]; then \
      test -f /usr/lib/jellyfin-ffmpeg/lib/dri/iHD_drv_video.so; \
    fi; \
    apt-get purge -y gnupg; \
    apt-get autoremove -y; \
    rm -rf /var/lib/apt/lists/*

# Default for local and PR builds. nightly.yml and docker.yml pass the newest proven version,
# and the appliance updates cloudflared itself at runtime (core/cloudflared_update.py).
ARG CLOUDFLARED_VERSION=2026.12.2
RUN set -eux; \
    case "${TARGETARCH:-amd64}" in \
      amd64) cfarch=amd64 ;; \
      arm64) cfarch=arm64 ;; \
      arm) cfarch=arm ;; \
      *) cfarch=amd64 ;; \
    esac; \
    curl -fsSL --retry 5 --retry-delay 5 \
      "https://github.com/cloudflare/cloudflared/releases/download/${CLOUDFLARED_VERSION}/cloudflared-linux-${cfarch}" \
      -o /usr/local/bin/cloudflared; \
    chmod +x /usr/local/bin/cloudflared; \
    cloudflared --version; \
    cloudflared --version | grep -F "${CLOUDFLARED_VERSION}"

# Faster SABnzbd/NZBGet PAR2 verify+repair (drop-in replacement for Debian par2).
# https://sabnzbd.org/wiki/installation/par2cmdline-turbo
ARG PAR2_TURBO_VERSION=1.4.0
RUN set -eux; \
    case "${TARGETARCH:-amd64}" in \
      amd64) par2arch=amd64 ;; \
      arm64) par2arch=arm64 ;; \
      arm) par2arch=armhf ;; \
      *) par2arch=amd64 ;; \
    esac; \
    curl -fsSL --retry 5 --retry-delay 5 "https://github.com/animetosho/par2cmdline-turbo/releases/download/v${PAR2_TURBO_VERSION}/par2cmdline-turbo-${PAR2_TURBO_VERSION}-linux-${par2arch}.zip" \
      -o /tmp/par2cmdline-turbo.zip; \
    python -m zipfile -e /tmp/par2cmdline-turbo.zip /tmp/par2cmdline-turbo; \
    install -m 0755 /tmp/par2cmdline-turbo/par2 /usr/local/bin/par2; \
    ln -sfn /usr/local/bin/par2 /usr/bin/par2; \
    rm -rf /tmp/par2cmdline-turbo.zip /tmp/par2cmdline-turbo; \
    par2 --version

WORKDIR /app
COPY --from=pyreqs /requirements.txt /tmp/requirements.txt
RUN python -m pip install --no-cache-dir --upgrade pip==26.3 \
    && python -m pip install --no-cache-dir --require-hashes -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt

COPY core ./core
COPY api ./api
COPY applications ./applications
COPY packaging/nginx/jellyfin-cf-origin.conf.template /etc/aio/nginx/jellyfin-cf-origin.conf.template
COPY main.py ./
COPY --from=frontend /ui/dist ./frontend/dist

# Keep image identity independent of environment overrides retained by updaters.
RUN python - <<'PY'
import os
from pathlib import Path

Path("core/_build.py").write_text(
    f"VERSION = {os.environ['AMM_VERSION']!r}\n"
    f"GIT_SHA = {os.environ['AMM_GIT_SHA']!r}\n",
    encoding="utf-8",
)
PY

VOLUME ["/config", "/data", "/downloads", "/media"]
EXPOSE 8080
CMD ["python", "main.py"]
