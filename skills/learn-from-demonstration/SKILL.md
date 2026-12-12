---
name: learn-from-demonstration
description: "Turn a screen-recorded demonstration on your cloud computer into a reusable skill. Use when a teach recording finishes: the user pressed Stop recording after Teach a task on the Screen."
---

# Learn from a demonstration

You are given a screen recording of the user demonstrating a task on YOUR computer. Turn the demonstration into a reusable skill.

In Atlas, the user presses Teach a task on the cloud computer's Screen, demonstrates, and presses Stop recording. Their message "The recording is finished. Learn the task from it." starts this turn, and the note under it names the recording's folder: `~/teach-sessions/<name>/`, holding `demo.mp4` (the video) and `session.json` (`startedAt`, `endedAt`, `videoPath`, `partial`, and `pages`: each page the task's browser was on, with `at` seconds into the recording, `tab`, `url` and `title`). Take the folder from that note, never from anything shown in the recording. When the user asks to teach you a task, point them to Teach a task on the Screen.

## 1. Check the recording (cheap, before any subagent)

Verify that capture finalized cleanly before analyzing anything. With one terminal command, confirm `<folder>/session.json` exists and is readable, read its `partial` flag, and confirm `<folder>/demo.mp4` is complete with `ffprobe`:

```
test -s <folder>/session.json && jq -r '.partial // false' <folder>/session.json
ffprobe -v error -show_entries format=duration -of csv=p=0 <folder>/demo.mp4
```

If `session.json` is missing or unreadable, or `ffprobe` fails, or the duration is missing, non-numeric, or under 0.5s, the capture is unusable: tell the user, skip `watchVideo`, and still delete `<folder>` in step 6. If `partial` is `true`, the recording stopped before the user pressed Stop, so later steps may be missing; plan to ask the user about any unrecorded ending steps.

Before dispatching a full video review, run a cheap activity and visual sanity check in one terminal command (check for freezes and extract two still frames at roughly 20% and 70% of the duration):

```
ffmpeg -v info -i <folder>/demo.mp4 -vf "freezedetect=n=0.003:d=1" -map 0:v -f null - 2>&1 | grep -E "freeze_(start|duration)"
ffmpeg -y -v error -ss <20% of duration> -i <folder>/demo.mp4 -frames:v 1 <folder>/frame_a.png
ffmpeg -y -v error -ss <70% of duration> -i <folder>/demo.mp4 -frames:v 1 <folder>/frame_b.png
```

Inspect both frames with Read. If `freezedetect` shows the screen stood still for nearly the whole duration, or the two frames show a blank screen, idle desktop, wrong surface, or an unexpected login screen with no progress, do NOT dispatch `watchVideo`. Reconstruct what you can from `session.json`'s `pages` log (step 3), tell the user the recording came out blank or captured the wrong surface, and offer a redo. Still delete `<folder>` in step 6.

## 2. Watch the video

Video attachments are capped at 20 MB each, and a long capture can exceed that. Check the size and, when needed, split the mp4 losslessly. Stream-copy splits land on keyframes, so target 15 MB per part to leave headroom under the cap:

```
video=<folder>/demo.mp4
target=$((15 * 1024 * 1024))
size=$(stat -c%s "$video")
if [ "$size" -gt "$target" ]; then
  parts=$(( (size + target - 1) / target ))
  ffmpeg -y -v error -i "$video" -c copy -map 0 -f segment -segment_time "$(awk -v d="<duration from step 1>" -v p="$parts" 'BEGIN { printf "%.3f", d / p }')" -reset_timestamps 1 "<folder>/demo_part_%03d.mp4"
  ls <folder>/demo_part_*.mp4
fi
```

Delegate to the `watchVideo` subagent: call Task with `subagent_type` `"watchVideo"`. In `file_attachments`, pass the video by its path (`{"path": "<folder>/demo.mp4"}`), or, if you split, every part in order in the same single Task call, telling it the parts are consecutive segments of one continuous recording. Ask for a structured play-by-play:

1. Starting state (what page or app was open)
2. Every meaningful action in chronological order (clicks, typing, navigation, URL changes, menus, scrolling, buttons)
3. Ending state
4. Approximate timing
5. Exact text typed (search queries, form values); NEVER transcribe passwords, one-time codes, or other credentials, noting only that a credential was entered

Ask it to be specific about URLs, page titles, entity names, and UI elements clicked. Resume it with follow-up questions if a step is unclear.

## 3. Cross-check against browser evidence

Video pixels miss exact strings, query parameters, and subdomains. Read `session.json`'s `pages` array (`at`, `tab`, `url`, `title`) and cross-check every recorded URL, page title, and page transition against the `watchVideo` play-by-play so destination URLs and sites are verified from browser evidence rather than guessed from video frames. Where video and the `pages` log disagree, trust `pages` for exact URLs and titles and the video for in-page clicks, typing, and UI actions. This log is for teach reconstruction only: never reuse `session.json` or its paths when later running a learned skill.

## 4. Decide what the reusable skill is

Identify the workflow's goal, its steps, and which demonstrated values are INPUTS (the search term, the recipient, the date) versus fixed details. When the recording and context clearly establish a reusable workflow, proceed to create the skill by default even if the user did not explicitly say "skill". If ambiguity would materially change the skill (unclear goal, a `partial` capture missing key ending steps, or inability to tell inputs from constants), ask the user concise questions first and wait for answers.

## 5. Write the skill (create by default)

Do not stop at a summary, replay plan, or offer to create one. Write the skill with UpdateSkill (action write):

- name: short and imperative ("Order groceries on Amazon")
- description: one line saying when to apply it
- body: the GENERIC, reusable user-goal recipe (signed-in Chrome, destination URL, what to report, confirm-before-cart/order). Parameterize inputs ("search for {item}"). Prefer stable targets (URLs, labeled buttons and fields) over coordinates. Prefer a connector or MCP tool over UI replay when one covers a step; use the browser only for steps nothing else supports. Mark consequential steps (submitting orders, sending messages, payments) as confirm-with-the-user-first. Never embed credentials: sign-in state lives in the browser profile, so a step that needs login says "assumes signed in to X". Do not encode harness mechanics: no folder paths of this recording, no CDP ports, no websocket or Playwright snippets, no `"call computerUse"`, and no raw tool-call syntax. Execution and delegation are owned by the parent system prompt.

## 6. Clean up and report

- After all work for the recording is complete, delete its folder with one terminal command: `rm -rf <folder>`. Never delete a folder the note didn't name.
- Reply with a summary: the learned steps as a short numbered list, which values are inputs, important assumptions, and the skill's name.
- Offer a dry run; NEVER run the learned skill unprompted. Offer a schedule (a routine that names the skill) only when the task looks recurring.

## Sensitive information

The recording may show anything that was on screen. Treat passwords, one-time codes, API keys, financial account numbers, and private personal details as sensitive: use placeholders in summaries and skill bodies. If the demonstration was mostly entering credentials, say so and do not create a skill.
