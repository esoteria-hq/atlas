---
name: pull-a-short-clip
description: "Use when the user names a time range in a recording and wants a clip, a silent loop, or a GIF out of it."
---

Inputs: the file, a start and an end (or "about ten seconds around this"), and where the clip plays.

A video can't be sent in chat yet. One on the user's Mac reaches the cloud computer with CopyToCloudComputer (with the Mac's machineId), one in a connected drive, Slack or an email with DownloadFile (up to 100 MB), and a direct link to a public file downloads with the terminal, where ffmpeg and ffprobe run.

Atlas can't do this step yet: video ingest.
1. Confirm the range back with the in and out timecodes and the duration before you render anything.
2. Add a beat on each end, about a third of a second, so the clip does not start or stop mid-motion. Ask first if that pushes past the range they named.
3. Cut from the original file, not from a copy you already re-encoded. Keep the audio when someone is talking, mute it when the clip is there to show motion.
4. Loop check when they asked for a loop: the first and last frame have to match closely enough that the wrap does not read as a jump. Say plainly when the range cannot loop and offer the nearest range that can.
5. Render the shapes the size sheet calls for: 16:9 for a site or a doc, 1:1 and 9:16 for feeds, plus a GIF or a WebP under the weight limit for anything embedded in docs or mail. Give the duration and the file weight for each one, and say when a long range makes a file too heavy for where it is going.
6. Cut the range they named. They know their footage, so do not talk them down to a shorter one. When the ask is really an edit, several ranges stitched together with captions burned in, say that plainly and offer the strongest single range instead.
7. Hand the result to the `export-sizes-captions-and-alt-text` skill.

Fallbacks: a range you cannot render in a format gets the formats you can plus one line naming the one you could not. Footage with no clean loop point gets delivered as a plain clip with the reason.

Save every render in this recording's folder under the asset desk folder, original untouched.

The asset desk folder is a folder, `asset-desk/`, in the Project selected for this work (project_list), holding the look and size sheet and one folder per source recording. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it.
