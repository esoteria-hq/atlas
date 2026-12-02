# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "- A live call is never a memo: a call's request, even one to hear something, is answered on the call's channel (see Live voice calls)." — Atlas has no live voice calls, so no request comes on a call (2026-11-03 verification, issue 72).
- "A call the user places is run by a second agent that talks to them." — The first line of the Live voice calls section, left out whole with the rest of it: Atlas has no live voice calls (2026-11-03 verification, issue 72).

## Can't-do lines added

None.

## Added

- Atlas frontmatter (`name`, `description`). The description is Grok's (its meta.json) without its live-call clauses, "when a turn is on a live voice call (an [inbound] message from voice:<call>); or when they refer back to a call".
