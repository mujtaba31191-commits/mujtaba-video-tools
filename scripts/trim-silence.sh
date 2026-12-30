#!/bin/bash
# Usage: trim-silence.sh input.mp4 [output.mp4]
# Trims silent gaps with Auto-Editor (--margin 0.3s).
# If trimming fails, the original is kept — a render never breaks here.
set -u
IN="${1:?input.mp4 required}"
OUT="${2:-${IN%.*}-trimmed.mp4}"
AUTO_EDITOR="${AUTO_EDITOR_BIN:-$HOME/workspace/tools/auto-editor}"

if "$AUTO_EDITOR" "$IN" --margin 0.3s -o "$OUT" && [ -s "$OUT" ]; then
  echo "$OUT"
else
  echo "trim failed, keeping original: $IN" >&2
  cp "$IN" "$OUT"
  echo "$OUT"
fi
