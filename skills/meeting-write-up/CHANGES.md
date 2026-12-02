# What changed from the captured texts

This package merged Atlas's earlier `meeting-write-up`, Grok Bot's served `meetings` skill and
Muse's `meeting-follow-up` skill, then five marketplace template skills (SOURCE.json lists each;
`merged` marks the template ones). Harness v2 ticket 26
(`.scratch/atlas-harness-v2/issues/26-brief-skills-rewritten.md`) rewrote it in Grok Bot's skill
style, after the marketplace's run-the-debrief and themes-across-meetings: a when-to-use
description, Inputs, numbered Steps naming each tool as it is called now, Grok's summary layout as
the Output shape (word for word, example included), the follow-up, what chat does with it, Rules,
and a section on changing the write-up. Names follow the spec's mapping table
(`.scratch/skills-upgrade/spec.md`, "The mapping table").

## Kept

From Grok's `meetings`: the opener on not joining meetings, the summary layout and its example,
and the pitfalls (now under Rules). From Muse's `meeting-follow-up`: a calendar entry isn't a
record of what was said, separating decisions from proposals, owners and dates only when set,
quoting and asking where accounts disagree, confirming the user can open a recording, speaker
names and timestamps, separate actions done only when asked, the follow-up only to attendees the
user confirms, and where else meeting records live. From Atlas: the transcript paging with
ReadBriefTranscript and ReadMeetingTranscript, Record and ReadMessageFile, GenerateBrief in chat,
earlier facts never proof of what was said here. From echo: the recap note's rules. From
follow-through-agent: mapping each item and the receipt. From account-book: the four kinds of item,
flagging what has no owner or date, closing what the meeting resolved, and a "needs a look" list.
From sell-bot: naming feature asks and the day's patterns.

## Added

- Inputs, naming the user's verdicts on recent write-ups and their brief notes, which win (`docs/adr/2026-10-29-brief-notes-amend-personal-brief-skills.md`).
- The Rolodex step, with each person's newer mail and messages winning over a page (spec, People and companies).
- A **Follow-up** after Next Steps for a meeting with someone from outside the user's company, so the write-up carries the follow-up drafted; in chat it is drafted with DraftExternalMessage and comes back as a card. Since 2026-11-04 a write-up run drafts it too, once per meeting, since a brief run has a routine run's tools (`docs/adr/2026-11-04-built-in-briefs-get-a-routines-tools.md`).
- **Updating the deal**, since 2026-11-09: after a meeting with someone from outside the user's company, the write-up updates the one open deal the call was about with EditCrmRecord (a next-steps note in next-steps-note's format, the next step, the close date only when the customer stated one) and adds the new people as contacts, unless the user switched it off; no deal, or more than one the call doesn't name, changes nothing and the write-up asks which (`docs/adr/2026-11-09-a-write-up-updates-the-deal-in-the-crm.md`); the run is told the open deals at the attendees' companies, counted, and who already waits on a card to be added, after a live check updated one of two deals and proposed the same contact on each call. It takes what crm-update-proposal changes from call-follow-ups' `new-call-watch`, but makes the change itself instead of staging a diff for a yes, as the user asked.
- Promises kept as Open items with UpdateOpenItems, closed when the meeting resolved them, in place of account-book's thread table.
- A figure the machine transcript garbled is given as heard and called unsure wherever it appears, the Follow-up included (2026-11-03 verification, issue 41: "30 6 thousand" became a confident 30,600 in the summary and the follow-up).
- Records Atlas didn't make: Granola and Gong first for a meeting with someone from outside, read as Atlas's transcript is, Follow-up included, and the write-up saying which record it came from (2026-11-09; Granola is on for every user, `docs/adr/2026-11-09-granola-starts-on.md`).
- Records Atlas didn't make: a write-up run with no recording is handed the app holding the user's notes, since Atlas writes up an outside meeting it didn't record on its own once Granola has its notes (2026-11-09).

## Deleted

- "No meeting tools are in your tool list." — Grok's; false for Atlas, which has GenerateBrief, ReadBriefTranscript and its own recordings.
- "Never post or send meeting details" — Grok's "Meeting details" section, written for a bot in shared channels; Atlas works for one user.
- "In a Page, give each topic and Next Steps its own section with the same bullets." — Grok's Page is its canvas document, which Atlas lacks.
- "Use this shape for the report when a meeting ends and whenever the user asks for meeting notes or a summary." — the Output shape heading and the description say when.
- "Fill gaps in a transcript with the agenda, shared notes, chat messages and later emails." — Muse's; a write-up says only what was said.
- "recordings from their glasses through the Audio Notes skill when it is available," — Muse's; Atlas has no Audio Notes skill and no glasses.
- "a local file under `~/workspace/notes/` works well, or" — Muse's; Atlas keeps the write-up on the meeting's page.
- "When the user would rather not connect an app, a file made with `WriteDocument` works well." — the same: the write-up is kept on the meeting's page.
- "Put the recap where the user wants it." — the recap is the write-up's Follow-up, drafted to a card in chat.
- "Send a recap with `DraftExternalMessage`" — a recap is drafted, never sent by Atlas: it comes back to the user as a card.
- "Hand it back as text they can copy. When their mail, Notion, or Drive is connected, offer to save it as an unsent draft, a page, or a doc" — echo's step 6; the follow-up is text in the write-up, drafted to a card or saved with SaveEmailDraft in chat.
- "Ask one thing when it is not already obvious: is this going to the customer, or to their own team." — echo's step 1; a write-up run can't ask, so the note is written for the customer unless it is clearly internal.
- "with email-management, task-management and scheduling, and check for existing tasks before adding new ones" — the steps name the tools, and reuse the Open item a meeting changes.
- "keep its open threads in the account file in the Project selected for this work (project_list)" — account-book's; Projects are gone (`docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md`), and promises are Open items.
- "log each feature request and bug they raised in `requests.csv`" — sell-bot's; the same, and the write-up names the asks instead.
- "Say back what you found before you change anything: who was there, the date, and how many items you pulled." — account-book's; "show the plan before you act" covers it.
- "Turn each into an open thread with what it is, who owns it (them or us), the date it was raised" — account-book's thread table; an Open item holds this.
- "Write the next steps. At most five, each an action with an owner and a date. Nothing vague." — account-book's; the Next Steps section does this.
- "When Linear is connected and a thread is a product request or a bug, offer to open or link an issue" — account-book's; the write-up names the asks and chat maps each item to a task when asked.
- "With no calls that day, stay quiet." — sell-bot's digest; the user asked, so the answer is one line.
- "[Microsoft Teams](https://teams.microsoft.com/)" — the Microsoft connection reads Teams transcripts, so the line names it instead of the website.
- "a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections" — AskToConnect is the route from a write-up; the Connectors page explains custom connections.
- "Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." — the list names each source, and GetDynamicTools shows which are connected.
- "A short list of decisions and actions is often more useful than a full summary." — the layout is kept short already.
- "Offer to turn dated actions into tasks or reminders." — "Acting on it in chat" maps each item.
- "The `sources` frontmatter is the allowlist for this workflow." — the `sources` line says what the write-up reads; since 2026-11-04 a brief run has a routine run's tools whatever it names.
- "A personal package with this exact name replaces this entire default." — "Changing this write-up" says it, with brief notes first.
- "Map each decision or commitment to a reply, CRM update, task, calendar hold, workspace record, or no action." — follow-through-agent's; a workspace record is no longer a destination.

## Replaced

- "Keep it under 200 words unless they ask for more, or unless memory holds a different length they picked." → "Keep it as short as the meeting allows: every line the customer needs, nothing they would skim past. The user's own length wins when they asked for one." — The developer's rule: no fixed limits in skills; Atlas judges what is enough (2026-11-03 verification, issue 65).

## Description

- `description` rewritten in Grok Bot's built-in pattern (the moment, what it comes before, the neighbouring skill by name): recap-email's and promise-tracker's moments folded in here, the developer's decision (2026-11-04, .scratch/verification-2026-11-03/phase-d/decisions.md; issue 64).

## Merged: call-follow-ups' `recap-email` and `promise-tracker`

Atlas first imported both on their own. recap-email was a near-duplicate of this skill's Follow-up and promise-tracker of its who owes what, so both folded in here by the developer's decision (2026-11-04, .scratch/verification-2026-11-03/phase-d/decisions.md; issue 64): recap-email's draft rules join The follow-up, and promise-tracker becomes "Who owes what", with Open items keeping the open ones.

## Added

- "6. Follow the user's voice (in chat, GetUserVoice reads it): their greeting, sign-off and signature. Open with the greeting line, never the body." — recap-email's Draft, "the owner" as the user.
- "7. List the user's side of the next steps first, then the customer's. Add only the links or documents agreed on the call, one line each, and any access or trial details promised, with who needs to do what. Close with the agreed next meeting, or one concrete proposal for it." — recap-email's structure, steps 3 to 6.
- "8. Address it to the external attendees who were actually on the call, copying the user's colleagues who were there. Ask before changing who it goes to." — recap-email's Deliver.
- "9. With no transcript, or one too short to hold the call, say so and offer to draft from the user's notes instead." — recap-email's rule, without its fixed two minutes.
- "1. From the transcript, take each commitment as who promised what, to whom, by when (the date said, or "date not set"), in both directions. A commitment is something someone said they would do. Do not infer commitments from tone." — promise-tracker's step 1 and rule.
- "2. Read the account's open Open items, and close any that the call or the mail since shows was delivered." — promise-tracker's step 2.
- "3. Keep each commitment still open as its own Open item with UpdateOpenItems, naming the account and the call it came from." — promise-tracker's step 3.
- "4. Answer in two short lists, **We owe** and **They owe**, each line as what, owner, due date and source call. For a date not set, suggest one in the follow-up." — promise-tracker's Output.
- "Offer CRM tasks for the user's side, and create them only after the user says yes. Never chase the customer directly." — promise-tracker's last lines and rule.

## Replaced

- "Use SaveEmailDraft instead when they'll finish it in their mail" → "Use SaveEmailDraft instead only when they ask to keep it in their mailbox" — Email drafts Grok's way: a draft is a DraftExternalMessage card, and a mailbox draft only when asked for (the developer's decision 4, issue 64).

## Not taken

- "Save the email in Drafts (SaveEmailDraft)" — recap-email's Deliver; a draft is a DraftExternalMessage card unless the user asks to keep it in their mailbox.
- "Length: under 150 words in the body." — A fixed length; The follow-up keeps it as short as the meeting allows.
- "Gong and Granola are equal inputs here; use Granola notes for the meetings Gong did not record." — Records Atlas didn't make lists where meeting records live.

## A lasting change is the user's own version

Brief notes are retired (docs/adr/2026-11-04-a-lasting-change-is-the-users-own-skill.md; 2026-11-03 verification, issue 61): a saved note never reached a write-up done in chat. Inputs no longer name the notes, and the section on changing this skill sends a lasting change to the user's own version of it, written with only that change, which loads wherever the skill does. Which meetings get a brief stays the set_meetings switch.
