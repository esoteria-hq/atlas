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

## Merged: account-book's `Outreach and follow-up drafts`

Its three message shapes (outreach, follow-up after a call, nudge on a quiet thread) and its guardrails come in as the section "Message shapes".

## Added

- "Read the account's history first: earlier threads, meeting notes, the Rolodex and Open items. A note that ignores what already happened reads worse than no note." — step 1; the account file was the bot's own, so the history is read from Atlas's sources
- "Anchor every message to one real thing: a dated signal with its source, something the person said, or a thread one side owes. No generic openers and no flattery." — step 2
- "Outreach: four sentences at most, one ask, and the ask is a question. Say who the user is only if the reader would not know." — step 3
- "Follow-up after a call: what was decided, what each side owes with a date, and the one thing the user needs back. Short." — step 4
- "Nudge on a quiet thread: name the thread, name the date it was raised, give them an easy out, and ask one question." — step 5
- "Offer a second version only when the user is unsure of tone, and say what is different about it in one line." — step 7
- "Never invent a mutual connection, a quote, a case study or a customer name. Never claim someone said something they did not. Never write a deadline the user did not agree to." — its guardrails
- "Save a draft the user will finish with `SaveEmailDraft` and say it is waiting in their drafts. A send goes through `DraftExternalMessage` and its review card." — step 6; a send goes through Atlas's review card instead of a yes in the conversation

## Not taken

- "Read the account file first." — the account file lived in the bot's own folder; Atlas reads the threads, notes, Rolodex and Open items
- "When they want it in Slack, post only after an explicit yes." — Atlas's DraftExternalMessage card is the approval
- "Save the sent-or-not status against the thread in the account file." — the bot's own file; Atlas reads sent mail itself

## Merged: follow-through-agent's `follow-through-drafts`

Only its closing rule comes in, applied to Open items; drafting a reply, task or CRM note is what warm-outreach and crm-work already do.

## Added

- "A promise this message keeps is an Open item (`UpdateOpenItems`): close it as done only after evidence confirms the action happened, such as the sent message, the logged record or the held meeting. A draft, or a send whose outcome is uncertain, doesn't close it." — "Mark a loop Closed only after evidence confirms the action occurred."; Atlas's loops are Open items, resolved as fulfilled

## Not taken

- "From an approved loop, draft the required customer/internal reply, CRM next step or note, owned task, calendar follow-up hold, or workspace status." — the drafting this skill and crm-work already do
- "Never send or write automatically." — Atlas's rule is its review card for a send, and a requested reversible record edit runs (docs/adr/2026-10-15-requests-authorize-ordinary-work.md)
- "Any delegated portion of this skill follows `agent-orchestration`." — teammate bots and their delegation contract; Atlas has none

## Replaced

- "Follow up in real threads, re-engage and write relationship-aware messages." → "When the user wants to write to someone they already know: a check-in after a call, a nudge on a quiet thread, reviving a dormant contact, an intro, a note to a customer ('follow up with Dana about pricing'), read this and the real thread before you draft. Someone never contacted is cold-outreach; a reply that came in is reply-handling." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).
