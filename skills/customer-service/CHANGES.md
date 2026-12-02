# What changed

This package is Atlas's own customer-service skill (adapted from the pinned sources in
SOURCE.json), with sell-bot's `support-desk` merged in (`.scratch/template-skills/spec.md`,
Merges): its billing trace, as `references/billing-trace.md`, copied as captured except for the
lines listed here. SOURCE.json's entry marked `merged` names the template, its creator and the
files it fed.

## Deleted

Nothing was deleted.

## Added

- "Read references/billing-trace.md for a billing question: what a customer was charged for, where their credits went, or who used up their credits." — SKILL.md's pointer to the merged reference.
- "Read-only toward every source. Each answer is a draft reply; sending it waits on its card. Never promise a fix date or sign in as the customer." — support-desk's opening and Never lines, with "a draft reply per draft-email" in Atlas's terms: a reply goes out from its card.

## Not taken

- "## Questions" — how-to, account and bug routing through the bot's setup.md, requests.csv and its bug-triage teammate; this skill's procedure already triages questions, and Atlas has no teammate bots.
- "## Fixes and launches" — heads-ups driven by the bug-triage teammate's fix messages and the bot's requests.csv.

## Replaced

- "Draft responses, triage customer issues, prepare escalations and knowledge articles." → "When one of the user's customers writes in with a problem or question: a support ticket, a bug, a complaint, a billing or credits question, an escalation, or a help article to write ('a customer says they were charged twice'), read this before you draft the answer. A buyer answering sales outreach is reply-handling." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).
