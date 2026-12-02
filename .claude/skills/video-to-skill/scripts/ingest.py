#!/usr/bin/env python3
"""Download a video from a link, grab key frames, transcribe the audio,
then delete the video. Leaves frames + transcript in a work dir for Claude
to read and turn into a skill.

Usage:
    python3 ingest.py <url-or-local-file> [--out DIR] [--max-frames N]
                      [--model tiny|base|small|medium] [--keep-video]

Output (printed as JSON on the last line):
    {"workdir": ..., "frames": [...], "transcript": ..., "metadata": ...}
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def run(cmd, **kw):
    print("+", " ".join(str(c) for c in cmd), file=sys.stderr)
    return subprocess.run(cmd, check=True, **kw)


def ensure_deps():
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is required (apt-get install -y ffmpeg / brew install ffmpeg)")
    missing = []
    if not shutil.which("yt-dlp"):
        missing.append("yt-dlp")
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        missing.append("faster-whisper")
    if missing:
        run([sys.executable, "-m", "pip", "install", "-q", *missing])


def download(src, workdir):
    if os.path.isfile(src):  # local file: copy so we never delete the original
        dst = workdir / ("video" + Path(src).suffix)
        shutil.copy(src, dst)
        return dst, {"source": src}
    yt = shutil.which("yt-dlp") or "yt-dlp"
    run([yt, "--no-playlist", "-f", "mp4/bestvideo*+bestaudio/best",
         "--merge-output-format", "mp4", "--write-info-json",
         "-o", str(workdir / "video.%(ext)s"), src])
    video = next(p for p in workdir.glob("video.*") if p.suffix not in (".json", ".part"))
    meta = {"source": src}
    info = workdir / "video.info.json"
    if info.exists():
        d = json.loads(info.read_text())
        meta.update({k: d.get(k) for k in ("title", "uploader", "description", "duration")})
        info.unlink()
    return video, meta


def duration_of(video):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", str(video)], capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 0.0


def grab_frames(video, workdir, max_frames):
    fdir = workdir / "frames"
    fdir.mkdir()
    # Scene-change frames first (captures slide/screen changes in reels & tutorials)
    run(["ffmpeg", "-v", "error", "-i", str(video), "-vf",
         "select='gt(scene,0.3)',scale=720:-2", "-vsync", "vfr",
         "-frames:v", str(max_frames), str(fdir / "scene_%03d.jpg")])
    frames = sorted(fdir.glob("*.jpg"))
    if len(frames) < max_frames // 2:  # static-ish video: fall back to even sampling
        dur = duration_of(video) or 60
        n = max_frames - len(frames)
        fps = max(n / dur, 1 / 600)
        run(["ffmpeg", "-v", "error", "-i", str(video), "-vf",
             f"fps={fps:.5f},scale=720:-2", "-frames:v", str(n),
             str(fdir / "even_%03d.jpg")])
        frames = sorted(fdir.glob("*.jpg"))
    return [str(f) for f in frames]


def transcribe(video, workdir, model_size):
    audio = workdir / "audio.wav"
    try:
        run(["ffmpeg", "-v", "error", "-i", str(video), "-vn", "-ac", "1",
             "-ar", "16000", str(audio)])
    except subprocess.CalledProcessError:
        return None, "no audio track"
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel(model_size, device="cpu", compute_type="int8")
        segments, info = model.transcribe(str(audio), vad_filter=True)
        lines = [f"[{s.start:6.1f}s] {s.text.strip()}" for s in segments]
    except Exception as e:  # e.g. model download blocked/offline
        print(f"transcription failed: {e!r}", file=sys.stderr)
        return None, f"transcription failed: {type(e).__name__}"
    finally:
        audio.unlink(missing_ok=True)
    tpath = workdir / "transcript.txt"
    tpath.write_text(f"# language: {info.language} (p={info.language_probability:.2f})\n"
                     + "\n".join(lines) + "\n")
    return str(tpath), info.language


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--out")
    ap.add_argument("--max-frames", type=int, default=16)
    ap.add_argument("--model", default="small")
    ap.add_argument("--keep-video", action="store_true")
    a = ap.parse_args()

    ensure_deps()
    workdir = Path(a.out or tempfile.mkdtemp(prefix="video2skill_")).resolve()
    workdir.mkdir(parents=True, exist_ok=True)

    video = None
    try:
        video, meta = download(a.src, workdir)
        frames = grab_frames(video, workdir, a.max_frames)
        transcript, lang = transcribe(video, workdir, a.model)
        meta["language"] = lang
        (workdir / "metadata.json").write_text(json.dumps(meta, indent=2))
    finally:
        if video and video.exists() and not a.keep_video:
            video.unlink()
            print(f"deleted video {video}", file=sys.stderr)

    print(json.dumps({"workdir": str(workdir), "frames": frames,
                      "transcript": transcript,
                      "metadata": str(workdir / "metadata.json")}))


if __name__ == "__main__":
    main()
