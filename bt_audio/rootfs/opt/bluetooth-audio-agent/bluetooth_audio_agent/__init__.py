import os

# The version comes only from bt_audio/config.yaml (Dockerfile: ARG BUILD_VERSION -> ENV BT_AUDIO_VERSION).
__version__ = os.getenv('BT_AUDIO_VERSION', 'dev')
