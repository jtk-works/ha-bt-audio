FROM debian:bookworm-slim
# The HA Supervisor passes BUILD_VERSION from config.yaml: the single source of the version.
ARG BUILD_VERSION=dev
ARG BUILD_ARCH=amd64
ENV BT_AUDIO_VERSION=$BUILD_VERSION
# No .pyc writes into /opt at runtime: the AppArmor profile (apparmor.txt) gives the code read-only access.
ENV LANG=C.UTF-8 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/opt/bluetooth-audio-agent
# snapclient from the Snapcast release, not Debian: bookworm's 0.26.0 crashes (SIGSEGV) with the pulse player
# when Music Assistant pauses or switches streams. libasound2-plugins: snapclient plays through ALSA's pulse plugin
# (audio_zones.player_arg), because its own pulse player crashes the same way in 0.35 too.
ARG SNAPCLIENT_VERSION=0.35.0
RUN case "$BUILD_ARCH" in \
   amd64) deb_arch=amd64; sha=8b9ee34dbf77e89172903b95100063dc88f1cf7bfa0e41a8caf3d6a78856a60b ;; \
   aarch64) deb_arch=arm64; sha=4e0445eb1cf792da209f18f3d0aecb982595bd9b2530a313617be4321f43406d ;; \
   *) echo "unsupported arch: $BUILD_ARCH" >&2; exit 1 ;; \
 esac \
 && apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
 python3 python3-venv python3-pip pulseaudio-utils alsa-utils libasound2-plugins ca-certificates curl \
 && curl -fsSL -o /tmp/snapclient.deb \
 "https://github.com/snapcast/snapcast/releases/download/v${SNAPCLIENT_VERSION}/snapclient_${SNAPCLIENT_VERSION}-1_${deb_arch}_bookworm_with-pulse.deb" \
 && echo "$sha  /tmp/snapclient.deb" | sha256sum -c - \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends /tmp/snapclient.deb \
 && apt-get purge -y curl && apt-get autoremove -y \
 && rm -rf /tmp/snapclient.deb /var/lib/apt/lists/* \
 && snapclient --version && aplay -L | grep -qx pulse
COPY rootfs /
RUN test -f /opt/bluetooth-audio-agent/bluetooth_audio_agent/main.py \
 && chmod 755 /opt/bluetooth-audio-agent/snapclient-bin/* \
 && python3 -m venv /opt/bluetooth-audio-agent/venv \
 && /opt/bluetooth-audio-agent/venv/bin/pip install --no-cache-dir -r /opt/bluetooth-audio-agent/requirements.txt \
 && /opt/bluetooth-audio-agent/venv/bin/python -c "import bluetooth_audio_agent.main"
WORKDIR /opt/bluetooth-audio-agent
EXPOSE 8765/tcp
# The Supervisor restarts the add-on when it turns unhealthy (watchdog on in the add-on Info tab).
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
 CMD ["/opt/bluetooth-audio-agent/venv/bin/python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/v1/health', timeout=5)"]
CMD ["/opt/bluetooth-audio-agent/venv/bin/uvicorn","bluetooth_audio_agent.main:app","--host","0.0.0.0","--port","8765"]
