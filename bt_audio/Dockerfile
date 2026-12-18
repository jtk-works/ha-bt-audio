FROM debian:bookworm-slim
# The HA Supervisor passes BUILD_VERSION from config.yaml: the single source of the version.
ARG BUILD_VERSION=dev
ENV BT_AUDIO_VERSION=$BUILD_VERSION
ENV LANG=C.UTF-8 PYTHONUNBUFFERED=1 PYTHONPATH=/opt/bluetooth-audio-agent
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
 python3 python3-venv python3-pip pulseaudio-utils snapclient alsa-utils ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY rootfs /
RUN test -f /opt/bluetooth-audio-agent/bluetooth_audio_agent/main.py \
 && python3 -m venv /opt/bluetooth-audio-agent/venv \
 && /opt/bluetooth-audio-agent/venv/bin/pip install --no-cache-dir -r /opt/bluetooth-audio-agent/requirements.txt \
 && /opt/bluetooth-audio-agent/venv/bin/python -c "import bluetooth_audio_agent.main"
WORKDIR /opt/bluetooth-audio-agent
EXPOSE 8765/tcp
CMD ["/opt/bluetooth-audio-agent/venv/bin/uvicorn","bluetooth_audio_agent.main:app","--host","0.0.0.0","--port","8765"]
