# What changed

This package is Atlas's own adaptation of the sources SOURCE.json lists. Template skills from Grok
Bot's marketplace were merged into it (`.scratch/template-skills/spec.md`, "Merges"; SOURCE.json
lists each, `merged`): their useful lines folded in, in this package's style, and the rest left out.
Every addition below is quoted with where it came from; every line left out of a merged skill is
named with why. Lines false about Atlas never came in: the template's own bot, its folders and
setup file, teammate bots and their delegation contract, its widgets, and approvals by a yes in the
conversation (Atlas's review card for a send instead).

## Deleted

Nothing was deleted. Atlas's own text is unchanged; the merges only add to it.

## Merged: sequencer's `sequencer-core`

Its conditional step engine (required and optional steps, the region-to-channel map, skip reasons), its dry run and its review list come in as the section "Conditional steps". Atlas's campaign tools run the sequence; LinkedIn and WhatsApp touches stay drafts in chat.

## Added

- "Check each step's condition, channel and region before running it." — "Evaluate `condition`, `channel_allowlist`, and `region` before every step."
- "The channel map (region to allowed channels) is the user's. A common starting example, not a lock: US and Canada email plus LinkedIn; EMEA and APAC email plus LinkedIn, plus WhatsApp when a phone exists. Whatever the user confirmed wins." — Channel map
- "An optional step is skipped when its condition fails (no phone, no profile URL, a channel not allowed), and the skip reason is kept. A required step with a missing asset pauses that person and asks. Never invent a phone, an address or a profile URL to satisfy a step." — Optional steps and Required steps
- "A CRM opportunity past the user's pause stage pauses that person; read the real stage field, never assume a label. Honour the already-touched window the user set and recent CRM activity: never pitch someone who is mid-thread." — CRM pause and Already touched
- "LinkedIn and WhatsApp touches stay drafts in chat for the user to paste." — as the note decides
- "Before a routine runs a sequence, run it once on 5 to 10 real people, drafts only, and show the samples." — Dry run
- "The review list: due today; drafts staged, by channel; paused by the CRM; skipped for a missing channel asset; one line per person (company, contact, channel, draft, one clause on why this person now); and the decisions needed, blockers only. With nothing due, a routine stays quiet and chat says Nothing due." — Review list format and Daily loop step 9

## Not taken

- "Read `/workspace/sequencer/state.md` for the tracker reference, the channel map, the pause" — the template's own bot and its folders, which Atlas lacks; the campaign plan holds these
- "Load the tracker per sheet-brain. Re-read it, never trust a cached copy." — sheet-brain is the template's own skill; Atlas's campaign tools keep the sequence state
- "Write to the CRM without an explicit yes in that conversation." — this skill's CRM record-keeping runs within the campaign's requested scope
- "Treat the vendor this recipe was built on as the user's vendor." — about the template's author

## Replaced

- "Plan and coordinate audience, messages, sequence, sender and results." → "When the user wants to reach many people over several touches: plan, run, pause, change or stop an outbound campaign or sequence, or email a batch of prospects ('email these 200 VPs a 3-step sequence'), read this before you build the list or draft. One person's message is cold-outreach; how a campaign did is campaign-review." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).
