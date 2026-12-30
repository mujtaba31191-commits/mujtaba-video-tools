#!/usr/bin/env python3
"""Reusable video renderer for the YouTube automation pipeline.

Usage:
    python3 render_video.py specs/<name>.json [output.mp4]

SPEC FORMAT (JSON):
{
  "title": "Human-readable title",
  "slug": "file-name-stem",
  "format": "short",            # "short" -> 1080x1920, "long" -> 1920x1080
  "fps": 30,
  "tts_engine": "piper",        # default since 2026-12-30 (user's pick).
                                # Piper models by "language": hi ->
                                # hi_IN-pratham-medium (male Hindi, user's
                                # preferred Hindi voice), en ->
                                # en_US-lessac-medium. Set "voice":
                                # "piper:<model-name>" to override the model,
                                # or "tts_engine": "hatch" for the old TTS.
                                # If Piper fails, falls back to hatch TTS.
                                # IMPORTANT: Hindi voice_lines must be in
                                # Devanagari script for Piper (Roman Hindi
                                # is mispronounced); captions may stay Roman.
  "voice": "avocado_v2:rumi",   # fallback / hatch TTS voice id
  "language": "en",             # "hi" for Hindi narration, else "en"
  "pitch": 1.30,                # rubberband pitch factor (kid voice)
  "auto_editor": true,          # default since 2026-12-30 (user's pick):
                                # after assembly, Auto-Editor trims silent
                                # gaps (--margin 0.3s). Any failure or a
                                # suspicious result keeps the untrimmed
                                # video; it never fails the render.
  "subtitles": "en",            # default since 2026-12-30 (user's rule:
                                # subtitles always in English). After the
                                # trim, faster-whisper (small) writes an
                                # English .en.srt sidecar next to the MP4 —
                                # Hindi audio is translated to English.
                                # Set false to skip. Never fails the render.
  "scene_pad": 1.2,             # extra seconds of video after the voice line ends
  "kenburns": {"zoom_from": 1.0, "zoom_to": 1.12},
  "output": "output/<slug>.mp4",# default output (overridable via argv[2])
  "scenes": [
    {
      "image": "assets/scene-1.png",  # REQUIRED, relative to the spec file's dir.
                                      # The orchestrating agent pre-generates this
                                      # with media.generate_image (the media pipeline
                                      # is agent-only; this script validates the file).
      "image_prompt": "...",          # kept for documentation / regeneration
      "voice_line": "Red! Red scooter!",
      "caption": "RED",               # big color word, burned in
      "caption_color": [235, 45, 45], # RGB for the caption fill
      "subcaption": "Red scooter",    # smaller white line under the caption
      "duration_hint": 3.2            # optional floor for scene length (seconds)
    }
  ]
}

PIPELINE PER SCENE:
  1. validate image file (exists, non-empty, openable)
  2. TTS voice_line -> voice.mp3, pitch-shift -> voice-pitched.mp3
     (rubberband, with asetrate fallback; fails loudly on error)
  3. scene duration = max(audio seconds + scene_pad, duration_hint)
  4. render 30fps frames: gentle Ken Burns zoom+pan over the scene image,
     big caption + subcaption burned in with a pop-in
  5. encode scene to H.264 + AAC, audio padded with silence to scene length
ASSEMBLY: concat all scene segments, verify with ffprobe, write final MP4.

The script fails loudly (non-zero exit, clear message) on any problem and
never writes a silent or zero-byte file.
"""
import json, math, os, subprocess, sys
from PIL import Image, ImageDraw, ImageFont

TTS_BIN = os.environ.get("TTS_BIN", "/opt/hatch/bin/tts")
PIPER_BIN = os.environ.get(
    "PIPER_BIN",
    os.path.expanduser("~/workspace/tools/piper-tts-venv/bin/piper"))
PIPER_VOICES_DIR = os.environ.get(
    "PIPER_VOICES_DIR",
    os.path.expanduser("~/workspace/tools/piper-voices"))
PIPER_MODELS = {"hi": "hi_IN-pratham-medium",
                "en": "en_US-lessac-medium"}
AUTO_EDITOR_BIN = os.environ.get(
    "AUTO_EDITOR_BIN",
    os.path.expanduser("~/workspace/tools/auto-editor"))
WHISPER_PYTHON = os.environ.get(
    "WHISPER_PYTHON",
    os.path.expanduser("~/workspace/tools/piper-tts-venv/bin/python"))
TRANSCRIBE_SCRIPT = os.environ.get(
    "TRANSCRIBE_SCRIPT",
    os.path.expanduser("~/workspace/tools/transcribe.py"))
FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FORMATS = {"short": (1080, 1920), "long": (1920, 1080)}


def fail(msg):
    print(f"RENDER FAILED: {msg}", file=sys.stderr, flush=True)
    sys.exit(1)


def run(cmd, msg, **kw):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    except FileNotFoundError:
        fail(f"{msg}: command not found: {cmd[0]}")
    if r.returncode != 0:
        fail(f"{msg}: exit {r.returncode}: {(r.stderr or r.stdout or '')[:500]}")
    return r


def non_empty(path, what):
    if not os.path.isfile(path):
        fail(f"{what} missing: {path}")
    if os.path.getsize(path) == 0:
        fail(f"{what} is zero bytes: {path}")


def probe_duration(path):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", path], f"ffprobe duration of {path}")
    try:
        return float(r.stdout.strip())
    except ValueError:
        fail(f"could not parse duration of {path}: {r.stdout!r}")


def synth_voice(text, voice, pitch, out_mp3, workdir, tag, language="en",
                engine="piper"):
    raw = os.path.join(workdir, f"{tag}-raw.mp3")
    done = False
    if engine == "piper":
        model_name = (voice[len("piper:"):] if voice.startswith("piper:")
                      else PIPER_MODELS.get(language, PIPER_MODELS["en"]))
        model = os.path.join(PIPER_VOICES_DIR, model_name + ".onnx")
        raw_wav = os.path.join(workdir, f"{tag}-raw.wav")
        try:
            p = subprocess.run([PIPER_BIN, "-m", model, "-f", raw_wav],
                               input=text.encode("utf-8"),
                               capture_output=True)
            ok = (p.returncode == 0 and os.path.isfile(raw_wav)
                  and os.path.getsize(raw_wav) > 0)
        except OSError:
            ok = False
        if ok:
            r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", raw_wav,
                                raw], capture_output=True)
            done = (r.returncode == 0 and os.path.isfile(raw)
                    and os.path.getsize(raw) > 0)
        if not done:
            print(f"  scene {tag}: Piper failed, falling back to hatch TTS",
                  flush=True)
    if not done:
        fallback_voice = ("avocado_v2:rumi" if voice.startswith("piper:")
                          else voice)
        p = subprocess.run([TTS_BIN, "speak", "--voice", fallback_voice,
                            "--language", language,
                            "--output", raw, "--text-stdin"],
                           input=text.encode("utf-8"),
                           capture_output=True)
        if p.returncode != 0 or not os.path.isfile(raw) \
                or os.path.getsize(raw) == 0:
            fail(f"TTS failed for scene {tag}: exit {p.returncode}: "
                 f"{(p.stderr or b'').decode()[:300]}")
    # pitch up (kid voice), with fallback chain from the alphabet project
    r1 = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", raw,
                         "-af", f"rubberband=pitch={pitch}", out_mp3],
                        capture_output=True)
    if r1.returncode != 0 or not os.path.isfile(out_mp3) \
            or os.path.getsize(out_mp3) == 0:
        r2 = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", raw, "-af",
                             f"asetrate=44100*{pitch},aresample=44100,"
                             f"atempo={1.0 / pitch}", out_mp3],
                            capture_output=True)
        if r2.returncode != 0 or not os.path.isfile(out_mp3) \
                or os.path.getsize(out_mp3) == 0:
            fail(f"pitch-shift failed for scene {tag}")
    return probe_duration(out_mp3)


def luminance(rgb):
    r, g, b = rgb
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255.0


def fit_font(text, target_h, max_w):
    size = target_h
    while size > 30:
        f = ImageFont.truetype(FONT_PATH, size)
        if f.getlength(text) <= max_w:
            return f
        size -= 6
    return ImageFont.truetype(FONT_PATH, 30)


def render_scene(img, scene, W, H, fps, dur, kb, frames_dir, idx):
    n = max(1, int(round(dur * fps)))
    z0, z1 = kb.get("zoom_from", 1.0), kb.get("zoom_to", 1.12)
    sw, sh = img.size
    cap_rgb = tuple(scene.get("caption_color", [255, 255, 255]))
    stroke = (25, 25, 60) if luminance(cap_rgb) > 0.68 else (255, 255, 255)
    cap_font = fit_font(scene.get("caption", ""), 170, W - 80)
    sub_font = fit_font(scene.get("subcaption", ""), 76, W - 120)
    cap_text, sub_text = scene.get("caption", ""), scene.get("subcaption", "")
    cap_cy = int(H * 0.115)

    for i in range(n):
        t = i / max(1, n - 1)
        z = z0 + (z1 - z0) * t                      # zoom in over the scene
        s = max(W * z / sw, H * z / sh)
        fw, fh = math.ceil(sw * s), math.ceil(sh * s)
        big = img.resize((fw, fh), Image.LANCZOS)
        x = int((fw - W) * t)                       # gentle left-to-right pan
        y = int((fh - H) * 0.5)
        frame = big.crop((x, y, x + W, y + H)).convert("RGBA")

        # caption pop-in during the first quarter second
        pop = 1.0 + 0.28 * max(0.0, 1.0 - (i / fps) / 0.25)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        cf = ImageFont.truetype(FONT_PATH, max(30, int(cap_font.size * pop)))
        d.text((W // 2, cap_cy), cap_text, font=cf, anchor="mm",
               fill=cap_rgb + (255,),
               stroke_width=max(5, cf.size // 9), stroke_fill=stroke + (255,))
        if sub_text:
            d.text((W // 2, cap_cy + int(cf.size * 0.75) + 8), sub_text,
                   font=sub_font, anchor="mm", fill=(255, 255, 255, 255),
                   stroke_width=4, stroke_fill=(25, 25, 60, 255))
        frame = Image.alpha_composite(frame, layer)
        frame.convert("RGB").save(os.path.join(frames_dir, f"f{i:04d}.jpg"),
                                  quality=92)
    return n


def auto_edit(output, workdir, W, H):
    """Trim silent gaps with Auto-Editor; keep the original on any problem."""
    if not os.access(AUTO_EDITOR_BIN, os.X_OK):
        print("  auto-editor: binary not found, skipping trim", flush=True)
        return
    trimmed = os.path.join(workdir, "auto-edited.mp4")
    if os.path.exists(trimmed):
        os.remove(trimmed)
    try:
        orig_dur = probe_duration(output)
        p = subprocess.run(
            [AUTO_EDITOR_BIN, output, "--output", trimmed,
             "--margin", "0.3s", "--quiet", "--no-cache",
             "--preset", "veryfast", "-crf", "20"],
            capture_output=True, timeout=1200)
    except (OSError, subprocess.TimeoutExpired, SystemExit) as e:
        print(f"  auto-editor: failed ({e}), keeping untrimmed video",
              flush=True)
        return
    if p.returncode != 0 or not os.path.isfile(trimmed) \
            or os.path.getsize(trimmed) == 0:
        print("  auto-editor: failed, keeping untrimmed video", flush=True)
        return
    try:
        new_dur = probe_duration(trimmed)
        r = run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=width,height", "-of", "csv=p=0",
                 trimmed], "ffprobe auto-edited resolution")
        w, h = (int(x) for x in r.stdout.strip().split(","))
    except SystemExit:
        print("  auto-editor: output unreadable, keeping untrimmed video",
              flush=True)
        return
    if (w, h) != (W, H) or new_dur < 2.0 \
            or new_dur < 0.4 * orig_dur or new_dur > 1.05 * orig_dur:
        print(f"  auto-editor: suspicious result ({orig_dur:.1f}s -> "
              f"{new_dur:.1f}s, {w}x{h}), keeping untrimmed video",
              flush=True)
        return
    os.replace(trimmed, output)
    print(f"  auto-editor: trimmed silence {orig_dur:.1f}s -> "
          f"{new_dur:.1f}s", flush=True)


def make_english_subtitles(output, language):
    """Write an English .en.srt sidecar via faster-whisper; never fatal."""
    srt = os.path.splitext(output)[0] + ".en.srt"
    try:
        p = subprocess.run([WHISPER_PYTHON, TRANSCRIBE_SCRIPT, output,
                            language], capture_output=True, text=True,
                           timeout=1800)
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"  subtitles: failed ({e}), continuing without", flush=True)
        return
    if p.returncode == 0 and os.path.isfile(srt) \
            and os.path.getsize(srt) > 0:
        print(f"  subtitles: English sidecar {srt}", flush=True)
    else:
        print("  subtitles: failed, continuing without", flush=True)


def main():
    if len(sys.argv) < 2:
        fail("usage: render_video.py specs/<name>.json [output.mp4]")
    spec_path = sys.argv[1]
    non_empty(spec_path, "spec file")
    with open(spec_path) as f:
        spec = json.load(f)
    base_dir = os.path.dirname(os.path.abspath(spec_path))
    render_root = os.path.dirname(os.path.abspath(__file__))

    fmt = spec.get("format", "short")
    if fmt not in FORMATS:
        fail(f"unknown format {fmt!r}, expected one of {list(FORMATS)}")
    W, H = FORMATS[fmt]
    fps = int(spec.get("fps", 30))
    voice = spec.get("voice", "avocado_v2:rumi")
    engine = spec.get("tts_engine", "piper")
    language = spec.get("language", "en")
    pitch = float(spec.get("pitch", 1.30))
    pad = float(spec.get("scene_pad", 1.2))
    kb = spec.get("kenburns", {})
    scenes = spec.get("scenes", [])
    if not scenes:
        fail("spec has no scenes")
    slug = spec.get("slug", os.path.splitext(os.path.basename(spec_path))[0])
    output = sys.argv[2] if len(sys.argv) > 2 else spec.get("output")
    if not output:
        fail("no output path: pass as argv[2] or set spec['output']")
    if not os.path.isabs(output):
        output = os.path.join(base_dir, output)
    os.makedirs(os.path.dirname(output), exist_ok=True)

    workdir = os.path.join(render_root, "work", slug)
    os.makedirs(workdir, exist_ok=True)
    print(f"rendering '{spec.get('title', slug)}': {len(scenes)} scenes, "
          f"{W}x{H}@{fps}fps", flush=True)

    segments = []
    for idx, sc in enumerate(scenes, 1):
        tag = f"s{idx:02d}"
        img_path = sc.get("image", "")
        if not os.path.isabs(img_path):
            img_path = os.path.join(base_dir, img_path)
        non_empty(img_path, f"scene {idx} image")
        try:
            img = Image.open(img_path).convert("RGB")
        except Exception as e:
            fail(f"scene {idx} image unreadable ({img_path}): {e}")

        line = (sc.get("voice_line") or "").strip()
        if not line:
            fail(f"scene {idx} has no voice_line")
        voice_mp3 = os.path.join(workdir, f"{tag}-voice.mp3")
        audio_dur = synth_voice(line, voice, pitch, voice_mp3, workdir, tag,
                              language=language, engine=engine)

        dur = max(audio_dur + pad, float(sc.get("duration_hint", 0)))
        frames_dir = os.path.join(workdir, f"{tag}-frames")
        os.makedirs(frames_dir, exist_ok=True)
        # clear stale frames
        for fn in os.listdir(frames_dir):
            os.remove(os.path.join(frames_dir, fn))
        n = render_scene(img, sc, W, H, fps, dur, kb, frames_dir, idx)

        seg = os.path.join(workdir, f"{tag}.mp4")
        run(["ffmpeg", "-y", "-v", "error", "-framerate", str(fps),
             "-i", os.path.join(frames_dir, "f%04d.jpg"),
             "-i", voice_mp3,
             "-af", "apad", "-t", f"{dur:.3f}",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium",
             "-c:a", "aac", "-ar", "44100", "-b:a", "128k", seg],
            f"encode scene {idx}")
        non_empty(seg, f"scene {idx} segment")
        segments.append(seg)
        print(f"  scene {idx}/{len(scenes)}: {dur:.2f}s ({n} frames), "
              f"voice {audio_dur:.2f}s", flush=True)

    lst = os.path.join(workdir, "concat.txt")
    with open(lst, "w") as f:
        for seg in segments:
            f.write(f"file '{seg}'\n")
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
         "-i", lst, "-c", "copy", output], "concat segments")
    non_empty(output, "final output")
    if spec.get("auto_editor", True):
        auto_edit(output, workdir, W, H)
    if spec.get("subtitles", "en"):
        make_english_subtitles(output, language)

    # ---- verification ----
    r = run(["ffprobe", "-v", "error", "-show_entries",
             "stream=codec_name,codec_type,width,height",
             "-show_entries", "format=duration,size", "-of", "json", output],
            "verify output")
    info = json.loads(r.stdout)
    streams = info.get("format", {})
    vstreams = [s for s in info.get("streams", [])
                if s.get("codec_type") == "video"]
    astreams = [s for s in info.get("streams", [])
                if s.get("codec_type") == "audio"]
    if not vstreams or vstreams[0].get("codec_name") != "h264":
        fail("verification: no H.264 video stream")
    if vstreams[0].get("width") != W or vstreams[0].get("height") != H:
        fail(f"verification: resolution "
             f"{vstreams[0].get('width')}x{vstreams[0].get('height')}, "
             f"expected {W}x{H}")
    if not astreams or astreams[0].get("codec_name") != "aac":
        fail("verification: no AAC audio stream")
    size = int(float(streams.get("size", 0)))
    if size < 100_000:
        fail(f"verification: output suspiciously small ({size} bytes)")
    dur = float(streams.get("duration", 0))
    if dur <= 0:
        fail("verification: zero duration")
    print(f"OK: {output}", flush=True)
    print(f"  video: h264 {W}x{H}, audio: aac, "
          f"duration: {dur:.2f}s, size: {size / 1e6:.2f} MB", flush=True)


if __name__ == "__main__":
    main()
