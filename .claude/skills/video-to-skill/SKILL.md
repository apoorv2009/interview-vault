---
name: video-to-skill
description: Turn a video link (Instagram reel, YouTube, X, Loom, etc.) into a reusable Claude skill. Downloads the video, grabs key frames, transcribes the audio, writes a SKILL.md capturing what the video teaches, then deletes the video. Use when the user shares a video URL and says "learn this", "save this as a skill", "watch this", or runs /video-to-skill <url>.
argument-hint: <video-url> [skill-name]
allowed-tools: Bash(python3 *), Read, Write, Glob
---

# Video → Skill

Claude can't watch a video directly, so this skill converts it into things Claude *can* read
(frames + transcript), distills it into a skill, and cleans up.

Input: `$ARGUMENTS` — first token is the URL (or a local file path); optional second token is the skill name.

## Steps

1. **Ingest** — run the pipeline (downloads, extracts frames, transcribes, deletes the video):

   ```bash
   python3 "${CLAUDE_SKILL_DIR:-.claude/skills/video-to-skill}/scripts/ingest.py" "<url>"
   ```

   - The last stdout line is JSON: `workdir`, `frames` (list of jpg paths), `transcript`, `metadata`.
   - Options: `--max-frames 24` for long tutorials, `--model medium` for better accuracy
     (non-English / Hinglish audio), `--keep-video` to skip deletion.
   - If `transcript` is `null`, transcription failed (usually the Whisper model can't download —
     needs huggingface.co the first time). Say so, and build the skill from frames only.
   - Instagram/X sometimes require login. If yt-dlp fails with a login error, tell the user to
     re-run with cookies: add `--cookies-from-browser chrome` support by running yt-dlp manually,
     or download the file and pass the local path instead.

2. **Understand** — Read `metadata.json`, the full `transcript.txt`, and **every** frame image
   with the Read tool. Frames carry on-screen text, code, commands and UI steps that the audio
   often skips — treat them as primary content, not decoration. Translate non-English content.

3. **Write the skill** — pick a kebab-case name (use the 2nd argument if given) and create
   `.claude/skills/<name>/SKILL.md`:

   ```markdown
   ---
   name: <name>
   description: <what it does + when to trigger it, in one or two sentences>
   ---

   # <Title>

   Source: <url> (<uploader>, <title>)

   ## What this teaches
   <2–4 sentence summary>

   ## Steps / How to apply
   <numbered, concrete, actionable steps — commands, prompts, settings exactly as shown>

   ## Key details
   <exact prompts/code/config seen in frames, gotchas, tools mentioned>
   ```

   Rules: only include what the video actually shows or says — no invented steps. If something
   is unclear from frames/audio, mark it `(unclear in video)`. Put long code into files
   alongside SKILL.md and reference them.

4. **Clean up** — confirm the video is gone (the script deletes it), then remove the workdir:
   `rm -rf <workdir>`. Keep frames only if the user asked.

5. **Report** — tell the user the skill path, its name/description, and a 3-line summary.
