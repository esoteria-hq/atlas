---
name: "video-workflows"
description: "Use to plan and build any video: a launch or explainer from a link or brief, footage with captions and graphics, charts and slides, or a remake of a reference."
---

# Video workflows

One project per video in projects/<slug>/ (hyperframes-authoring), with `hf` = `HYPERFRAMES_NO_TELEMETRY=1 npx -y hyperframes@0.9.106`. Defaults unless the owner says otherwise: 16:9 at 1920x1080, 30 fps, 15 to 30 seconds, no voiceover or music, captions only over speech. A question or a loose idea gets a proposal, not a render.

## Every video
1. Plan 3 to 6 scenes (seconds, words on screen, media source) and build at once. Show the plan with the first contact sheet.
2. Check and preview with box-render-and-deliver. Change what they ask, check again, send a new sheet.
3. Render only when they approve the look or ask for the file.

## a) Launch or explainer from a link or brief
- Capture the page, typed in full: `HYPERFRAMES_CAPTURE_PROXY="${SAND_EGRESS_TUNNEL_PROXY_ADDR:+http://$SAND_EGRESS_TUNNEL_PROXY_ADDR}" HYPERFRAMES_NO_TELEMETRY=1 timeout 60 npx -y hyperframes@0.9.106 capture <url> --json`. In capture/, look at screenshots/contact-sheet.jpg, read extracted/visible-text.txt and tokens.json, and copy what you use into assets/.
- If it fails or times out, WebFetch the page for its words, colors, and image addresses, curl those into assets/, and have a browser subagent screenshot its first screen.
- Launch: hook (first 3 seconds), promise, three feature beats, proof or a number, call to action with the address. Explainer: one idea per scene and a diagram or chart per claim.

## b) Footage with captions, titles, and graphics
- Files: chat uploads land in /workspace/uploads. Drive links: download_file. Public links: curl. Over 25 MB needs a link. Use CopyToBox only if they offer their computer.
- Start the project from the clip (hyperframes-authoring) and ffprobe it. Trim with data-media-start and pre-cut long clips with ffmpeg into assets/.
- Captions: their SRT or transcript first, else transcribe (media-providers). `hf transcribe assets/words.json` (or the .srt) writes assets/transcript.json. Build compositions/captions.html with every group as a plain div, not a clip: 3 to 5 words, one group on screen at a time, each ended with `tl.set(group, { opacity: 0, visibility: "hidden" }, end)`, 80 to 120 px from the bottom and off faces. Mount it once with data-track-kind="captions". For a ready look, restyle from a `hf catalog --tag caption-style --json` component.
- Lower thirds, callouts, logo bugs, and titles are their own scene files on lane 2 over the video.

## c) Charts, titles, and slides
- Numbers come as a paste, CSV, or sheet. Never invent or quietly round one, and show the source on screen.
- Start from `hf catalog --query "bar chart" --json` and edit its data, colors, and labels.
- Slides: one scene per slide, 3 to 6 seconds, one reveal per point.

## d) Remake a reference video (local, no sign-in)
- Get the reference as a file. `hf measure cuts <ref> --json` lists every cut.
- Write a beat map per shot (start, layout, words, motion, colors) and rebuild it with the owner's content. Never copy logos, faces, footage, or music they have no rights to.
- Compare with `hf snapshot --at <times> --against <ref> --json` and `hf diff <ref> . --at <times> --json`. Fix the biggest gaps and stop after two rounds.
