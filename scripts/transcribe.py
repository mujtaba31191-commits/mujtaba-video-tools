#!/usr/bin/env python3
"""Transcribe audio/video with faster-whisper, subtitles ALWAYS in English
(user's rule, 2026-12-30): non-English audio is translated to English.
Usage: transcribe.py <file> [language] [model]   e.g. transcribe.py video.mp4 hi
Writes <file-stem>.en.srt next to the input and prints the English text.
Run with the tools venv python: ~/workspace/tools/piper-tts-venv/bin/python"""
import sys, os
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")  # xet downloads time out here
from faster_whisper import WhisperModel

path = sys.argv[1]
lang = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] != "auto" else None
model_name = sys.argv[3] if len(sys.argv) > 3 else "small"
model = WhisperModel(model_name, device="cpu", compute_type="int8",
                     download_root=os.path.expanduser("~/workspace/tools/whisper-models"))
task = "transcribe" if lang == "en" else "translate"  # translate -> English
segments, info = model.transcribe(path, language=lang, task=task, vad_filter=True)

def ts(s):
    h, s = divmod(s, 3600); m, s = divmod(s, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}".replace(".", ",")

lines, texts = [], []
for i, seg in enumerate(segments, 1):
    text = seg.text.strip()
    texts.append(text)
    lines.append(f"{i}\n{ts(seg.start)} --> {ts(seg.end)}\n{text}\n")
srt = os.path.splitext(path)[0] + ".en.srt"
with open(srt, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))
print(f"language: {info.language} ({info.language_probability:.0%}), subtitles: English")
print(" ".join(texts))
print(f"srt: {srt}")
