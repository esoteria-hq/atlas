# What changed

This package is Atlas's own meeting-brief skill, with three marketplace template skills merged in
(`.scratch/template-skills/spec.md`, Merges): account-book's "Account brief before a call" and
"Week ahead call prep", and sell-bot's `prep-page`. Harness v2 ticket 26
(`.scratch/atlas-harness-v2/issues/26-brief-skills-rewritten.md`) rewrote it in Grok Bot's skill
style with "Account brief before a call" as its reference: its Inputs line, its read-what-you-have
first step, its root-domain check, its Output shape (company in three lines, what changed
recently, who you are meeting, tech stack signals, where you left off, three questions), its
one-screen rule and its Fallbacks now carry the brief, with Atlas's meeting, preparation, refresh
and coverage lines around them. Each SOURCE.json entry marked `merged` names the template, its
creator and the file it fed.

## Kept

A late invite and a moved meeting handled by Atlas; pinning
the exact meeting and never briefing a cancelled, declined or started one; the purpose with guesses
labeled; never merging two people by a look-alike name; the web only for gaps, marked as outside
and dated; open loops, objections, risks and restrictions; an earlier edition compared and nothing carried
forward unchecked; retained campaign outcomes when `sales` is a
source; reading and writing the brief and nothing else. From account-book: the root-domain
check, the 90-day lines, tech stack signals, the user's notes kept labeled, three questions, the
never-invent fallbacks and the week-ahead mode. From sell-bot: a customer's numbers, three
untried features and three talking points, the homepage read, and the confirm note.

## Added

- The Rolodex-first step ("Read the account file first" in the reference) with the check of each person's mail, Slack and meetings since the page's updated day (spec, People and companies).
- The reference's "Who you are meeting" and "The company in three lines", from its output shape, which the merge had left to the default structure.
- The reference's "No attendee names" fallback, without asking: a brief run can't ask the user.
- How brief notes apply, and the `set_meetings` switch (`docs/adr/2026-10-29-brief-notes-amend-personal-brief-skills.md`).
- The confirm note is drafted in chat with DraftExternalMessage and comes back as a card.
- **The ask** and **Likely pushback** (2026-11-04), from sales-call-coach's "Pre-call plan" ("The ask, word for word, with a date and a time in it" and "The two objections most likely at this stage, and the first move on each"), for a meeting with someone from outside the user's company. "Pre-call plan" ships as its own skill (`skills/pre-call-plan`), so SOURCE.json doesn't list it as merged here.

## Deleted

- "Discover capabilities with GetDynamicTools and inspect their schemas before calling them." — the skill names the tool for each source it reads; a brief run looks up any other tool the way every run does.
- "Read recent correspondence, CRM deal context, relevant Slack discussions and wiki records" — the Rolodex replaced the wiki and the CRM copy; the skill reads it first, then the newer mail, Slack and meetings.
- "walk their homepage and signup once in the cloud computer's browser in ordinary chat" — the skill reads the homepage with WebFetch, which is quicker than driving the browser.
- "Cite what supports a consequential claim by its name, as the user knows it" — the instructions Atlas puts before every brief say it (`atlas/api/brief_execution.py`, BRIEF_INSTRUCTIONS).
- "Do not claim delivery before it is retained." — Atlas keeps the brief the run returns; the run claims nothing.
- "On first customization save a complete personal package under the same name without expected_version" — UpdateSkill's own description gives its version rules; a lasting change is now a brief note.
- "Save the brief into the account file and attach it here." — the reference's; Atlas keeps every brief on the meeting's page.
- "Save any new account you learned about into the account list, and save each block into that account's file." — account-book's own account files.
- "6. Product walk: the competitor-intel teammate's notes in the account file." — sell-bot's teammate; Atlas has none.
- "Mark prep in calls.csv." — sell-bot's own call list.

## A lasting change is the user's own version

Brief notes are retired (docs/adr/2026-11-04-a-lasting-change-is-the-users-own-skill.md; 2026-11-03 verification, issue 61): a saved note never reached a write-up done in chat. Inputs no longer name the notes, and the section on changing this skill sends a lasting change to the user's own version of it, written with only that change, which loads wherever the skill does. Which meetings get a brief stays the set_meetings switch.

## Changed 2026-11-11

- One brief a meeting replaces the 24-hour edition and its 30-minute refresh, which made two briefs of every
  daily meeting: the day before a first meeting with someone outside the user's company, about an hour before
  any other. A repeating meeting's brief due on its schedule is handed the last one the user was given and
  leads with what changed since; with nothing changed it says so in one line (step 12). A brief the user asks
  for is always whole. The confirm note is sent ahead of the meeting, on its day for a brief written the day
  before.
- A user's own version of this skill, saved before this change, keeps its older words (the 24-hour edition,
  the 30-minute refresh and its step 12). Atlas writes one brief a meeting at the times above whatever the
  version says, and the brief's run is told when a brief may be quiet, so such a version still works; the
  user gets these words by asking for their version to be rewritten from this one, or by deleting it.
