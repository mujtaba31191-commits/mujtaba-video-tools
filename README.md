# Mujtaba Video Tools

My personal video-editing toolchain — the scripts behind my YouTube Shorts,
kids' rhyme videos, and promo edits. Built and used by **Mujtaba Amin**
(Shopian, Jammu & Kashmir).

🌐 Website: https://mujtaba31191-commits.github.io/mujtaba-video-tools/

## The pipeline

```
Script / scenes
   │
   ▼
Piper TTS ────────── narration (Hindi: hi_IN-pratham-medium,
   │                  English: en_US-lessac-medium)
   ▼
FFmpeg assembly ──── scenes, captions, loudness, export
   │
   ▼
Auto-Editor ──────── trims silent gaps (--margin 0.3s,
   │                  keeps the original if trimming fails)
   ▼
faster-whisper ───── English subtitles (.en.srt sidecar;
                      Hindi audio is translated to English)
```

Animated titles and tool cards are made with **GSAP + HyperFrames**
(HTML compositions rendered to MP4) and **Remotion** (React video).
Voice-cloned narration uses **F5-TTS** for special videos.

## Tools & versions

| Tool | Version | Job |
|---|---|---|
| Piper TTS | 1.9.3 | Offline Hindi/English narration |
| Auto-Editor | 31.13.0 | Silence trimming |
| faster-whisper | 1.2.1 | Transcription + English subtitles |
| FFmpeg | 9.1 | Assembly, captions, loudnorm, export |
| GSAP | 3.15.1 | Animation in HTML compositions |
| HyperFrames | 0.10.81 | HTML → MP4 rendering |
| Remotion | 4.0.552 | React-based video |
| F5-TTS | 1.2.1 | Voice cloning (CPU, slow — special videos only) |

## Scripts

- `scripts/render_video.py` — the main renderer. Takes a JSON spec
  (see `examples/example-spec.json`), narrates each scene with Piper,
  assembles with FFmpeg, silence-trims with Auto-Editor, and writes an
  English `.en.srt` with faster-whisper.
  ```bash
  python3 scripts/render_video.py examples/example-spec.json output.mp4
  ```
- `scripts/piper-say.sh` — quick narration:
  ```bash
  scripts/piper-say.sh "text" output.wav [en|hi]
  ```
  Hindi lines must be in Devanagari script for Piper.
- `scripts/transcribe.py` — subtitles, always in English:
  ```bash
  python3 scripts/transcribe.py video.mp4 hi
  ```
- `scripts/trim-silence.sh` — Auto-Editor silence trim with a safe fallback.
- `scripts/clone-voice.sh` / `scripts/clone_voice.py` — F5-TTS voice
  cloning from a short reference recording (set `F5_REF_AUDIO` /
  `F5_REF_TEXT`). The reference recording itself is **not** in this repo.

## Setup notes

Paths default to `~/workspace/tools/…` and can be overridden with
environment variables: `PIPER_BIN`, `PIPER_VOICES_DIR`, `AUTO_EDITOR_BIN`,
`WHISPER_PYTHON`, `TRANSCRIBE_SCRIPT`, `TTS_BIN`.

- faster-whisper needs `av==17.1.0` pinned (av 19 breaks its audio decode)
  and `HF_HUB_DISABLE_XET=1` for model downloads on this machine.
- Default Whisper model is `small` — the `base` model outputs Hindi in
  Urdu script instead of Devanagari.
- Binaries, voice models, virtualenvs, and reference audio are kept out
  of git (see `.gitignore`); install the tools above and point the env
  vars at them.

## Rules this toolchain follows

- Subtitles are always in English.
- Hindi narration uses the Pratham (male) Piper voice.
- A failed trim or subtitle step never breaks a render — the untrimmed
  video is kept.
