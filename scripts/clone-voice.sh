#!/bin/bash
# Usage: clone-voice.sh "text to say" output.wav
# Synthesizes text in Mujtaba's cloned voice with F5-TTS (CPU, offline
# after first model download). See clone_voice.py for details/quirks.
set -e
TEXT="${1:?text required}"
OUT="${2:?output.wav required}"
exec "$HOME/workspace/tools/f5-tts-venv/bin/python" \
  "$HOME/workspace/tools/clone_voice.py" "$TEXT" "$OUT"
