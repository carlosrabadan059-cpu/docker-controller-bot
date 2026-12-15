# Named once, for FROM and for the label that says which base this is.
ARG BASE_IMAGE=alpine:3.25.0
FROM ${BASE_IMAGE}
ARG BASE_IMAGE

# Local beta built from the working tree, including uncommitted changes.
ARG VERSION=5.7.1-swarm-beta2
LABEL org.opencontainers.image.title="docker-controller-bot" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.source="https://github.com/carlosrabadan059-cpu/docker-controller-bot" \
      org.opencontainers.image.url="https://github.com/carlosrabadan059-cpu/docker-controller-bot" \
      org.opencontainers.image.licenses="GPL-3.0" \
      org.opencontainers.image.description="Control all your Docker containers from a single place: your Telegram." \
      org.opencontainers.image.documentation="https://github.com/carlosrabadan059-cpu/docker-controller-bot#readme" \
      org.opencontainers.image.authors="dgongut" \
      org.opencontainers.image.base.name="${BASE_IMAGE}"

ENV TZ=UTC \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install the same runtime dependencies for the selected target architecture.
RUN apk add --no-cache python3 py3-pip tzdata py3-paramiko openssh-client

COPY requirements.txt /app/
RUN PIP_BREAK_SYSTEM_PACKAGES=1 pip3 install --no-cache-dir -r /app/requirements.txt

# The build context supplies the fork, including src/swarm.py.
COPY src/ /app/
RUN test -s /app/swarm.py && \
    python3 -m compileall -q /app && \
    python3 -c "import swarm, container_listing" && \
    chmod +x /app/dcb_mute.py && \
    ln -s /app/dcb_mute.py /usr/local/bin/dcb-mute

# A remote ssh:// host whose link dies has to fail, not hang. The bot puts
# its own timeout on every read from the ssh pipe; these end the connection
# when the link itself is gone, which no read timeout can tell apart.
# Written as the system defaults, so a ~/.ssh/config mapped in still wins.
RUN mkdir -p /etc/ssh/ssh_config.d && \
    printf 'Host *\n    BatchMode yes\n    ConnectTimeout 10\n    ServerAliveInterval 10\n    ServerAliveCountMax 3\n' \
        > /etc/ssh/ssh_config.d/docker-controller-bot.conf

# Health check
# Healthy while the bot keeps taking work: a heartbeat the bot writes through
# the same workers that answer the buttons, so with every one of them stuck
# it stops. The old check only proved that python3 was installed.
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD python3 -c "import os, sys, time; sys.exit(0 if time.time() - os.path.getmtime('/tmp/dcb-heartbeat') < 120 else 1)" || exit 1

ENTRYPOINT ["python3", "docker-controller-bot.py"]

# When and from which commit, passed at build time:
#   --build-arg BUILD_DATE=$(date -u +%Y-%m-%dT%H:%M:%SZ) --build-arg VCS_REF=$(git rev-parse HEAD)
# Last on purpose: they change on every build, and anything after them would
# be rebuilt every time instead of coming from the cache.
ARG BUILD_DATE
ARG VCS_REF
LABEL org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.revision="${VCS_REF}"
