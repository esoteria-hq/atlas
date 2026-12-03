# Teach a task the way Grok Bot does

Status: complete (real-display capture proven by CI's cloud-computer conformance)

Source: Grok Bot's shipped code (`~/code/grok-re`): the host's teach-recording service
(`static/sand-host/x-ce1748b/sand-host/host-main.cjs`, `src/host/extensions/teach-recording/`),
its renderer controls (`static/v0781/extracted/dist/renderer/assets/chunk-teach-recording-controls-*.js`)
and its managed skill (`bots/skills/managed/learn-from-demonstration/SKILL.md`). Decided with the
developer on 2 Nov 2026: Grok Bot's chat flow, and Grok Bot's capture with no protection stop.

## Problem Statement

Teach Atlas records the cloud computer by piping a screenshot every half second into ffmpeg, about
two frames a second, and then never uses that video: one tool-free model call drafts the skill
from at most 40 screenshots taken two or more seconds apart and a count of input events. Quick
clicks, menus and typed values fall between the screenshots, so drafts miss steps. Capture also
stops whenever a guard sees a protected page, which ends demonstrations that touch a sign-in.
The user then reviews the draft in a separate window. Grok Bot's teaching, which the developer
wants Atlas's to match, records real video and has its agent learn from it in the chat.

## Solution

On the cloud computer's Screen, **Teach a task** starts a recording of the task's screen:
ffmpeg grabs the display itself (x11grab) at 15 frames a second, H.264, at most ten minutes. While
it records, the Screen shows a timer with **Stop recording** and **Discard recording**; the user
has control, as in Take over. Discard deletes it and tells Atlas nothing; the user keeps control
until their Hand back, as Grok Bot's Discard only stops without saving. Stop finishes the video, writes it with its
session file (start, end, the pages the task's browser was on, in order) into the cloud
computer's home folder under `teach-sessions/`, and puts the visible message "The recording is
finished. Learn the task from it." in the chat, which starts Atlas's turn there with the
recording's path for the model alone. The ten minutes running out does what Stop does, with no
press (Grok Bot's cap timer runs its own stop-and-save). With the chat still working, the
recording waits, published, and the turn starts as soon as the chat is free. A recording a
restart of the engine or the cloud computer cut off is discarded, as Grok Bot discards one its
app stops mid-way, and the task it gave the user goes back to Atlas.

Atlas follows the learn-from-demonstration skill, rewritten for Atlas from Grok Bot's: check two
frames, have the watchVideo Subagent describe every step (never transcribing a password or code),
cross-check URLs with the session's page log, decide inputs, write the skill with `skill_save`,
tell the user the steps, the inputs and the skill's name, offer a dry run, and delete the video.
The review window, the screenshot drafting and its model call go.

## User stories

1. As a user, I want a Teach a task button on the Screen, so that I can show Atlas a task.
2. As a user, I want to see that it is recording and for how long, with ten minutes at most.
3. As a user, I want Stop recording to have Atlas learn the task in my chat, so that I can talk about it there.
4. As a user, I want Discard recording to delete it, so that nothing is learned from it.
5. As a user, I want Atlas to see every click and typed value, so that the steps are complete.
6. As a user, I want Atlas never to write down a password or code it saw, so that my secrets stay out of the skill.
7. As a user, I want Atlas to tell me what it learned, which values change each time, and offer a dry run, never running it unasked.
8. As a user, I want the recording deleted once Atlas has learned from it.
9. As a user, I want a recording that came out blank or too short to be reported, not learned.
10. As a user, I want a recording that reaches its ten minutes, or whose task ends, to have Atlas learn from it on its own, as Stop does, and one a restart cut off discarded, as Grok Bot does; a recording never records again on its own.
11. As a user, I want a recording finished while Atlas is still working in my chat to be learned from as soon as the chat is free, with Discard recording until then.

## Implementation decisions

- Capture is ffmpeg's x11grab of the task's own display (its `DISPLAY`), 15 fps, `-t 600`,
  libx264 ultrafast, no audio, started and stopped by the cloud computer service; Stop sends
  SIGINT and waits for the file to close. No screenshot guard runs during capture (decided: Grok
  Bot's way; `docs/adr/2026-11-02-teaching-records-the-screen.md` replaces
  `2026-10-11-teaching-observes-only-explicit-demonstrations.md`).
- Human control and automation exclusion during a recording stay as they are.
- The session file (`session.json`: `startedAt`, `endedAt`, `videoPath`, `pages` with times) is
  written beside `demo.mp4` in `~/teach-sessions/teach-<UTC>-<uuid>/` in the home folder.
- The engine posts the user message with a nonce (once per recording), then starts a turn in that
  chat; the model alone is told the session folder. A recording with no chat open starts a chat.
- `skills/learn-from-demonstration/SKILL.md` becomes Atlas's own version, with no can't-do lines.
- `teaching.save`, `teaching.test` and the review window go; `teaching.start`, `.get`, `.finish`
  (Stop), `.cancel` (Discard) stay. Their stored rows follow expand-then-contract.

## Out of scope

Local Mac capture, microphone, recordings uploaded by the user, team sharing.
