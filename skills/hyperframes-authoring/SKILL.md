---
name: "hyperframes-authoring"
description: "Use whenever you create or edit a video project: folder layout, scene files, timing rules, and reusable catalog blocks."
---

# HyperFrames authoring

HyperFrames renders HTML, CSS, and GSAP to MP4 frame by frame from a paused timeline. `hf` below means `HYPERFRAMES_NO_TELEMETRY=1 npx -y hyperframes@0.9.106`, typed in full, run in the project folder. The variable keeps telemetry off. Never ask about telemetry, run `hf events`, `hf feedback`, `hf skills`, or `hf update`, pass `--json` to `init`, or ask the owner to type a command.

## New project
`cd /workspace/hyperframes-studio/projects && hf init <slug> --skip-skills`. Add `--resolution portrait` (9:16) or `--resolution square` when asked. From footage, add `--video <file> --skip-transcribe`: it copies the clip in, mounts it, and leaves the original alone. Delete the AGENTS.md, CLAUDE.md, and .cursorrules that init and capture write: these skills replace them. Then write NOTES.md: goal, shape, length, scenes, sources, versions, and paid calls.

## Layout
- index.html holds the root `<div id="root" data-composition-id="main" data-start="0" data-duration="20" data-width="1920" data-height="1080">` with only scene hosts, video, and audio.
- One scene per file, compositions/<scene>.html, all inside `<template>`. Its root is `<div id="root" data-composition-id="<scene>" data-width="1920" data-height="1080">`, styled `#root { position: absolute; inset: 0; }`.
- Mount each scene in index.html: `<div id="<scene>" data-composition-id="<scene>" data-composition-src="compositions/<scene>.html" data-start="0" data-duration="4" data-track-index="1" data-track-kind="graphics"></div>`. Every data-composition-src host needs data-composition-id, or lint fails with host_missing_composition_id. Host id, scene id, and timeline key are the scene name, or it renders frozen.
- Never write scenes inline in index.html: lint flags them.
- Every other image, clip, logo, font, and sound sits in assets/ and is referenced as assets/<file>.

## Rules
1. Each timed element has class="clip", data-start and data-duration in seconds, and an id prefixed with its scene. At most 3 per file: put a group in one clip and animate its children.
2. Each file, index.html too, builds one paused timeline and registers it under its composition id: `const tl = gsap.timeline({ paused: true })`, then `window.__timelines["<id>"] = tl` ("main" in index.html). Use fromTo, never from. Never nest a scene's timeline in the root's.
3. No Date.now(), unseeded Math.random(), timers, fetches, or repeat: -1.
4. Never tween display, visibility, or autoAlpha on a clip. Animate opacity and transforms.
5. A video needs data-has-audio="true" or muted. Every audio needs an id. Never play or seek media: trim with data-media-start.
6. Fonts by name: Inter, Montserrat, Outfit, Oswald, League Gothic, Archivo Black, Space Mono, JetBrains Mono, Playfair Display, Roboto, Poppins. Others need @font-face to a file in assets/fonts/.
7. Text is at least 28 px at 1080 and inside the 90% safe area. Put the title or hero on screen at frame 0: it is the thumbnail.
8. Keep the default GSAP script tag. curl any other remote file into assets/ first.

## Reuse first
`hf catalog --query "<what you need>" --json` searches blocks. `hf add <name> --json` installs one in compositions/ and prints a mount snippet: give it an id equal to its composition id, plus data-start, data-track-index, and data-track-kind, and replace its sample words before any snapshot. Components land in compositions/components/ as source to copy from, not to mount.

## Never on this computer
`hf media-use resolve`, `hf preview`, `hf share`, `hf publish`, `hf cloud`, and `hf reverse`. If HeyGen's HyperFrames plugin is installed, its skills are background reading and these rules win.
