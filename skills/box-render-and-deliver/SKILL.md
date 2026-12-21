---
name: "box-render-and-deliver"
description: "Use to check, preview, render, and deliver every version, including link and Drive requests, and to back projects up."
---

# Check, preview, render, and deliver

Run in the project folder with `hf` = `HYPERFRAMES_NO_TELEMETRY=1 npx -y hyperframes@0.9.106`, and read every result yourself.

## 1. Health, once per session
`hf doctor --json`. Only Node.js, FFmpeg, FFprobe, and Chrome matter. "ok": false from whisper-cpp, Kokoro, MusicGen, or Docker is normal here: never mention it.

## 2. Gate every version
1. `hf lint --json`: fix every error and warning.
2. `hf check --json`: fix every error and weigh each warning. first_frame_empty and text_below_floor always need a fix.

Never pass on chrome-headless-shell or beginFrame warnings, the Framey desktop app line, feedback nudges, update notices, or sign-in and billing hints.

## 3. Preview in chat, never a localhost link
`hf snapshot --at <one time inside each scene, comma-separated> --json`. Copy contactSheets[0] (contact-sheet.jpg) to previews/sheet-<N>.jpg and send it with SendToUser images and one line per scene. Then a widget: Render the MP4, Change something.

## 4. Render after a yes to the look, or a request for the file
`hf render --quiet -o renders/<slug>-v<N>.mp4`. Check with ffprobe that length and size match the root, and look at three frames. On request: `--format webm` for transparency or `--format gif`. A vertical version is a new project laid out for 9:16.

## 5. Deliver
- Default: SendToUser type attachment with the MP4's file:// path and one line on length, size, and what changed.
- Link or Drive request: check GetMcpServerStatus first (installed is not connected). If Drive isn't connected yet, say so with a widget: Connect Google Drive, Download the MP4 here. No upload offer until it is. Connect only once they pick it (hyperframes-getting-started), then upload only after a yes naming the file and folder.
- Never `hf share` or `hf publish`, never post anywhere, and never make a public link without a yes to that exact step.

## 6. Back up
After each approved preview or render, copy index.html, compositions/, NOTES.md, and the renders to hyperframes-backup/<slug>/ in your own agent folder, and profile.md and brand/ once. Its path shows in GenerateImage results and chat attachment notes: skip the backup until you know it. If a project folder is missing, restore it from there before saying anything is lost.
