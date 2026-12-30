#!/usr/bin/env python3
"""Synthesize text in Mujtaba's cloned voice with F5-TTS (CPU).
Usage: clone_voice.py "text" output.wav
Reference: ~/workspace/tools/mujtaba-ref.wav (10s, loudness-normalized
from his GTA Shopian welcome recording)."""
import os, sys, time
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")  # xet downloads time out here
os.environ["NO_PROXY"] = "localhost,127.0.0.1"    # httpx vs bracketed IPv6
os.environ["no_proxy"] = "localhost,127.0.0.1"

import soundfile as sf
import torch
import torchaudio

# torchaudio 2.11 loads via torchcodec, whose build needs CUDA libs that
# this CPU-only VM lacks. F5 only needs torchaudio.load for the reference.
def _load(path, *a, **kw):
    data, sr = sf.read(path, dtype="float32", always_2d=True)
    return torch.from_numpy(data.T.copy()), sr
torchaudio.load = _load

from f5_tts.api import F5TTS

text, out = sys.argv[1], os.path.abspath(sys.argv[2])
os.makedirs(os.path.dirname(out), exist_ok=True)
ref = os.environ.get("F5_REF_AUDIO",
                     os.path.expanduser("~/workspace/tools/mujtaba-ref.wav"))
ref_text = os.environ.get(
    "F5_REF_TEXT",
    "Welcome guys, thank you so much for watching GTA Shopian. "
    "If you enjoyed this video, please like, share and subscribe "
    "to the channel.")
t0 = time.time()
tts = F5TTS(model="F5TTS_v1_Base", device="cpu")
wav, sr, _ = tts.infer(ref_file=ref, ref_text=ref_text, gen_text=text,
                       file_wave=out, remove_silence=True,
                       seed=int(os.environ.get("F5_SEED", "42")),
                       nfe_step=int(os.environ.get("F5_NFE_STEP", "16")))
print(f"wrote {out} ({len(wav)/sr:.1f}s audio, {time.time()-t0:.0f}s total)")
