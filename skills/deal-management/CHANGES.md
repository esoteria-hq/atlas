# What changed

This package is Atlas's own deal-management skill (adapted from the pinned sources in
SOURCE.json), with two marketplace template skills merged in (`.scratch/template-skills/spec.md`,
Merges): sell-bot's `accounts` (its stages and next-touch spacing) and `proposal-desk`. Each
SOURCE.json entry marked `merged` names the template, its creator and the files it fed. The merged
text arrives as `references/stages-and-proposals.md`, copied as captured except for the lines
listed here.

## Deleted

Nothing was deleted.

## Added

- "Read references/stages-and-proposals.md for stage evidence and next-touch spacing when the team has no stage criteria of its own, and to write a proposal or open an expansion deal." — SKILL.md's pointer to the merged reference.
- "Keep each account's touch log, promises, deal and contract notes and proposal versions in its account file in the Project selected for this work (project_list), with the deal itself in the CRM when one is connected; with no Project selected, keep the file in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — sell-bot kept these in `accounts/<slug>.md` and pipeline.csv in its folder; a file that lasts across chats lives in a Project.

## Merged: sell-bot's `accounts`

Its "Stages" paragraph and the never-invent line come in; the metric rules went to
account-management.

## Added

- "Use the team's own stage names and criteria when it has them. With none, use these:" — this skill says not to assume a vendor stage vocabulary, so sell-bot's stages are the default only.
- "After the last follow-up with no reply, clear the next touch and list them as "propose lost" in the weekly review." — sell-bot's "clear next_touch", a pipeline.csv column, in words.
- "Invent a stage, a contact, a touch, or a number, or delete a touch log line." — sell-bot's Never line.

## Not taken

- "## Files in my folder" — sell-bot's own files; Atlas keeps an account file in a Project and the deal in the CRM.
- "## Sources" and "## Metrics" — taken into account-management.
- "## Teammates" — teammate bots; Atlas has none.

## Merged: sell-bot's `proposal-desk`

Its proposal, expansion deals, won-or-lost and never rules come in. Contract redlines stay with the
`contract-review` skill, as decided.

## Added

- "From the account file (what they asked, call learnings) and the user's prices and terms, kept in the Project. A missing price or term: ask the user, and offer to save the answer with the prices and terms." — "Prices and terms in setup.md": the bot's setup file, now a file in the Project.
- "An .html page made with `WriteDocument`, self-contained and under a page:" — "proposals/<slug>-<date>.html", a file in the bot's folder; Atlas makes the page with WriteDocument.
- "Draft a cover email with the proposal attached (`SaveEmailDraft`) when email is connected; sending it waits on its card." — "Attach it in chat with a cover email per draft-email, attached to the draft through UploadFile": Atlas saves the draft with the attachment, and a send goes out from its card.
- "From an expansion signal (the `account-management` skill), a call write-up, or the user: an open deal with stage expansion," — "From account-watch, call-wrap, or the user: a pipeline.csv row with stage expansion": account-watch went to account-management, call-wrap to meeting-write-up, and the deal lives in the CRM or account file.
- "Questions or redlines on the contract: the `contract-review` skill. Track open points in the account file until both sides agree." — redlines stay with contract-review, as decided; the tracking line stays.
- "the price change from the user's prices and terms" — "from Prices and terms", the bot's setup file.
- "Send a contract, offer a discount or term outside the user's prices and terms, or put one account's price in another's proposal." — sell-bot's Never line, "outside setup.md" in Atlas's terms.

## Not taken

- "For each change: what they want in plain words, the risk to the user, never softened, and a suggested position from setup.md, then draft the reply." — contract redlines are the `contract-review` skill's.

## Replaced

- "Assess deal progress, stakeholder coverage, blockers and close plans." → "When the user asks about one deal: where it stands, what blocks it, who is missing, how to close it, a close plan or proposal, or an expansion deal ('is the Acme deal real?'), read this before you judge it. The whole pipeline or forecast is pipeline-analysis; a customer's renewal or health is account-management." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).
