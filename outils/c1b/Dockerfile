# syntax=docker/dockerfile:1
# Use a staged, audited context; do not pass the application checkout as context.
ARG BASE
FROM ${BASE} AS c1-light
ARG BASE
ARG SOURCE_DATE_EPOCH=0
LABEL org.opencontainers.image.source="https://github.com/84dr55wgm2-eng/squabot-usine"
RUN printf '%s\n' "$BASE" | grep -Eq '^((docker\.io/)?library/)?ubuntu:24\.04@sha256:[0-9a-f]{64}$' \
    && apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       ca-certificates ffmpeg python3 git \
    && mkdir -p /usr/local/share/c1b-audit \
    && dpkg-query -W > /usr/local/share/c1b-audit/dpkg.txt \
    && ffmpeg -version > /usr/local/share/c1b-audit/ffmpeg.txt \
    && rm -rf /var/lib/apt/lists/*

FROM c1-light AS c1-render
# Pinned experimental version. Update SHA and notices together; not "latest".
ARG BLENDER_VERSION=4.5.4
ARG BLENDER_SHA256=2e6ef8e99fc36327270429ddc8e7bad2859dd878a5a137d2e0bf0f02f6792505
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       curl xz-utils libx11-6 libxext6 libxi6 libxfixes3 libxrender1 libxxf86vm1 libgl1 \
       libxkbcommon0 libxkbcommon-x11-0 libsm6 libice6 libxrandr2 libxinerama1 libgomp1 \
       libglib2.0-0t64 libdbus-1-3 fontconfig \
    && test "$(dpkg --print-architecture)" = amd64 \
    && curl --fail --silent --show-error --location --max-time 180 -o /tmp/blender.tar.xz \
       "https://download.blender.org/release/Blender4.5/blender-${BLENDER_VERSION}-linux-x64.tar.xz" \
    && printf '%s  /tmp/blender.tar.xz\n' "$BLENDER_SHA256" | sha256sum -c - \
    && mkdir -p /opt/blender \
    && tar -xJf /tmp/blender.tar.xz -C /opt/blender --strip-components=1 \
    && ln -s /opt/blender/blender /usr/local/bin/blender \
    && blender -b -noaudio --factory-startup --version > /usr/local/share/c1b-audit/blender.txt \
    && dpkg-query -W > /usr/local/share/c1b-audit/dpkg.txt \
    && rm -f /tmp/blender.tar.xz && rm -rf /var/lib/apt/lists/*

FROM c1-render AS c1-full-lab
# This target is NOT a public package; review the complete distribution first.
# Each font family must include its original copyright and licence text.
COPY fonts-reviewed/ /usr/local/share/fonts/c1b/
COPY requirements-verified.lock /tmp/c1b.lock
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends python3-venv \
    && python3 -m venv /opt/c1b-venv \
    && /opt/c1b-venv/bin/python -m pip install --require-hashes --only-binary=:all: -r /tmp/c1b.lock \
    && /opt/c1b-venv/bin/python -m pip check \
    && /opt/c1b-venv/bin/python -m pip list --format=json > /usr/local/share/c1b-audit/wheels.json \
    && fc-cache -f && dpkg-query -W > /usr/local/share/c1b-audit/dpkg.txt \
    && rm /tmp/c1b.lock && rm -rf /var/lib/apt/lists/*
ENV PATH="/opt/c1b-venv/bin:${PATH}"
