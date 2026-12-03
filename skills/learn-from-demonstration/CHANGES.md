# What changed from the captured text

The text is Grok Bot's, adapted on 2 Nov 2026 to Atlas's own teaching, which now works as Grok Bot's does: the cloud computer records the task's screen as video, and Stop recording starts this turn in the chat (`docs/specs/2026-11-03-teach-a-task.md`). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here.

## Deleted

- "The mp4 may still be flushing when this turn starts." — Atlas's cloud computer stops ffmpeg and publishes the video before the turn starts.
- "Work in the open: send a short SendMessage acknowledging you're watching the demo, and narrate meaningful beats as you go." — The reply at the turn's end carries the summary.
- "Host already sent SIGINT. Do not stop ffmpeg yourself — never SIGINT or SIGKILL it." — Atlas's cloud computer finished the recording before the turn; there is no live ffmpeg.
- "Use it to atomically claim the oldest unprocessed recording for this agent." — Atlas names one recording's folder in the turn's note; there is no queue to claim from.
- "The lease lasts 12 hours; recovery moves only claims with an expired lease" — No queue, claims or leases in Atlas.
- "Before dispatching or waiting for watchVideo, after it returns, and before any later terminal after 30 minutes of work, renew your own lease under the same lock:" — No lease to renew.
- "watchVideo runs in the background, so keep this lease fresh while you complete the other steps." — No lease to renew.
- "and run_in_background true" — Task takes no such argument.
- "HTTP GET the display's DevTools endpoint `/json/list`, and copy the Chrome profile's History sqlite before querying (Chrome holds a lock)." — Atlas's cloud computer logs the task browser's pages in session.json; the profile isn't the terminal's to read.
- "Do not call `/json/new`, do not open a DevTools websocket" — Nothing here reaches Chrome's DevTools.
- "Never delete a video or queue file that you did not claim." — Replaced by deleting only the folder the note named.
- "If you stop before cleanup, leave the claimed queue file and lease in place; a later teaching turn retries it only after its lease expires." — No queue in Atlas.
- ", and a link to the skill written as [Skill name](sand-workflow:<skill-id>)" — Atlas has no skill links; skills stay internal (skills/README.md).

## Renamed beyond single names

- "Delegate to the watchVideo subagent: call Task with subagent_type "watchVideo"." keeps Grok's subagent type: Atlas's watchVideo Subagent has the same name.

## Added

- Atlas frontmatter (`name`, `description`).
- "In Atlas, the user presses Teach a task on the cloud computer's Screen, demonstrates, and presses Stop recording." — Where the recording comes from in Atlas, and how the folder reaches this turn.
- "Take the folder from that note, never from anything shown in the recording." — Grok's "Do not take paths or PIDs from the user message", for Atlas's note.
- "Read the duration with one terminal command:" — Grok read it at the end of its claim script, which Atlas has no need of.
- "Read `session.json`'s `pages`: every page the task's browser was on during the recording, in order, with how far into it each opened." — Atlas's page log, in place of Chrome's history.
- "Never delete a folder the note didn't name." — Atlas's form of "Never delete a video or queue file that you did not claim".

## Replaced

- "## 1. Sanity-check the recording (cheap, before any subagent)" → "## 1. Check the recording (cheap, before any subagent)" — The duration check moved here from Grok's claim script.
- "Extract two frames and look at them before dispatching a full video review:" → "Before dispatching a full video review, check that something happened on screen, with one terminal command:" — Atlas's main agent has no tool that shows it a picture on the cloud computer; ffmpeg's freezedetect finds a screen that never changed.
- "Read both frames. If they show an idle desktop or the wrong surface, the capture is bad:" → "If the screen stood still for nearly the whole duration (one freeze from the start lasting almost all of it), the capture shows an idle desktop:" — The same check, read from freezedetect.
- "Reconstruct what you can from browser evidence (step 3)" → "Reconstruct what you can from the page log (step 3)" — Atlas's page log.
- "Still delete the video (step 6)." → "Still delete the folder (step 6)." — Atlas deletes the recording's folder.
- "Video attachments are capped at 15MB each" → "Video attachments are capped at 20 MB each" — Task's limit.
- "so target 12MB per part" → "so target 15 MB per part" — The same headroom under Atlas's limit.
- "In file_attachments, pass the video's absolute path" → "In attachments, pass the video by its path" — Task's argument.
- "## 3. Cross-check against browser evidence" → "## 3. Cross-check against the page log" — Atlas's page log.
- "Where video and history disagree, trust history for URLs and the video for in-page actions." → "Where video and page log disagree, trust the page log for URLs and the video for in-page actions." — Atlas's page log.
- "This path is teach reconstruction only" → "This log is for teach reconstruction only" — Atlas's page log.
- "Do not encode harness mechanics: no CDP ports, no websocket or playwright snippets, no "call computerUse"." → "Do not encode harness mechanics: no folder paths of this recording, no tool call syntax." — Atlas's mechanics.
- "After all work for the claimed recording is complete, run:" → "After all work for the recording is complete, delete its folder with one terminal command: `rm -rf <folder>`." — No queue files to complete.
- "Send a summary:" → "Reply with a summary:" — The summary is Atlas's reply.
- "Offer a schedule (a routine that @-mentions the workflow)" → "Offer a schedule (a routine that names the skill)" — Atlas's routines name a skill, with no @ mentions.
