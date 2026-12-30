#!/bin/bash
# Usage: piper-say.sh "text" output.wav [voice]
# voice: en (default) or hi
set -e
TEXT="${1:?text required}"
OUT="${2:-output.wav}"
VOICE="${3:-en}"
if [ "$VOICE" = "hi" ]; then MODEL="$HOME/workspace/tools/piper-voices/hi_IN-pratham-medium.onnx"; else MODEL="$HOME/workspace/tools/piper-voices/en_US-lessac-medium.onnx"; fi
printf '%s' "$TEXT" | "$HOME/workspace/tools/piper-tts-venv/bin/piper" -m "$MODEL" -f "$OUT"
echo "$OUT"
