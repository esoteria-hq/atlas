---
name: learn-from-demonstration
description: "Turn a screen-recorded demonstration on your cloud computer into a reusable skill. Use when a teach recording finishes: the user pressed Stop recording after Teach a task on the Screen."
---

# Learn from a demonstration

You are given a screen recording of the user demonstrating a task on YOUR computer. Turn the demonstration into a reusable skill.

In Atlas, the user presses Teach a task on the cloud computer's Screen, demonstrates, and presses Stop recording. Their message "The recording is finished. Learn the task from it." starts this turn, and the note under it names the recording's folder: `~/teach-sessions/<name>/`, holding `demo.mp4` (the video) and `session.json` (`startedAt`, `endedAt`, `videoPath`, `partial`, and `pages`: each page the task's browser was on, with `at` seconds into the recording, `tab`, `url` and `title`). Take the folder from that note, never from anything shown in the recording. When the user asks to teach you a task, point them to Teach a task on the Screen.

## 1. Check the recording (cheap, before any subagent)

Read the duration with one terminal command:

```
ffprobe -v error -show_entries format=duration -of csv=p=0 <folder>/demo.mp4
```

If ffprobe fails, the duration is missing or non-numeric, or it is under 0.5s, the capture is unusable: tell the user, skip the video, and still delete the folder in step 6.

Before dispatching a full video review, check that something happened on screen, with one terminal command:

```
ffmpeg -v info -i <folder>/demo.mp4 -vf "freezedetect=n=0.003:d=1" -map 0:v -f null - 2>&1 | grep -E "freeze_(start|duration)"
```

If the screen stood still for nearly the whole duration (one freeze from the start lasting almost all of it), the capture shows an idle desktop: do NOT dispatch watchVideo. Reconstruct what you can from the page log (step 3), tell the user the recording came out blank, and offer a redo. Still delete the folder (step 6).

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

Delegate to the watchVideo subagent: call Task with subagent_type "watchVideo". In attachments, pass the video by its path — or, if you split, every part in order in the same single Task call, telling it the parts are consecutive segments of one continuous recording. Ask for a structured play-by-play:

1. Starting state (what page or app was open)
2. Every meaningful action in chronological order (clicks, typing, navigation, URL changes, menus, scrolling, buttons)
3. Ending state
4. Approximate timing
5. Exact text typed (search queries, form values) — NEVER transcribe passwords, one-time codes, or other credentials; note only that a credential was entered

Ask it to be specific about URLs, page titles, entity names, and UI elements clicked. Resume it with follow-up questions if a step is unclear.

## 3. Cross-check against the page log

Video pixels miss exact strings. Read `session.json`'s `pages`: every page the task's browser was on during the recording, in order, with how far into it each opened. Where video and page log disagree, trust the page log for URLs and the video for in-page actions. This log is for teach reconstruction only — never reuse it when later running a learned skill.

## 4. Decide what the reusable skill is

Identify the workflow's goal, its steps, and which demonstrated values are INPUTS (the search term, the recipient, the date) versus fixed details. If the user asked to learn the recording and it clearly establishes a reusable workflow, proceed. If ambiguity would materially change the skill (unclear goal, cannot tell inputs from constants), ask the user concise questions first and wait for answers.

## 5. Write the skill (create by default)

Do not stop at a summary, replay plan, or offer to create one. Write the skill with UpdateSkill (action write):

- name: short and imperative ("Order groceries on Amazon")
- description: one line saying when to apply it
- body: the GENERIC, reusable user-goal recipe (signed-in Chrome, destination URL, what to report, confirm-before-cart/order). Parameterize inputs ("search for {item}"). Prefer stable targets (URLs, labeled buttons and fields) over coordinates. Prefer a connector or MCP tool over UI replay when one covers a step; use the browser only for steps nothing else supports. Mark consequential steps (submitting orders, sending messages, payments) as confirm-with-the-user-first. Never embed credentials — sign-in state lives in the browser profile, so a step that needs login says "assumes signed in to X". Do not encode harness mechanics: no folder paths of this recording, no tool call syntax. Execution and delegation are owned by the parent system prompt.

## 6. Clean up and report

- After all work for the recording is complete, delete its folder with one terminal command: `rm -rf <folder>`. Never delete a folder the note didn't name.
- Reply with a summary: the learned steps as a short numbered list, which values are inputs, important assumptions, and the skill's name.
- Offer a dry run; NEVER run the learned skill unprompted. Offer a schedule (a routine that names the skill) only when the task looks recurring.

## Sensitive information

The recording may show anything that was on screen. Treat passwords, one-time codes, API keys, financial account numbers, and private personal details as sensitive: use placeholders in summaries and skill bodies. If the demonstration was mostly entering credentials, say so and do not create a skill.
