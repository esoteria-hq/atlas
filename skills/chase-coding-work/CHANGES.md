# What changed from the captured text

The text is the 'engineering-lead-chase' skill of Grok Bot's marketplace template engineering-lead, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: engineering-lead-chase description: >- One pass over every tracked agent and PR: unstick what you can, escalate only what needs a human, and stay silent when everything is healthy. ---" — The captured text carried its own frontmatter; the package's SKILL.md has Atlas's.

## Replaced

- "read its latest transcript and either send a concrete follow-up" → "read its latest transcript (CodingAgent dump) and either send a concrete follow-up (CodingAgent reply)" — Names Atlas's reads and follow-up of a coding job.
- "open the failing check, find the root cause," → "read the failing check (RunAppAction app=github, pull_request_read with method get_status), find the root cause," — Names Atlas's GitHub read of a pull request's checks.
- "Only merge yourself if the user explicitly allowed it for that PR or repo." → "Only merge yourself if the user explicitly allowed it for that PR or repo (in this chat, or in this routine's instruction): RunAppAction merge_pull_request once its checks pass (the `using-github` skill)." — Atlas merges only what the user asked for, after its checks pass (.scratch/coding-agents/issues/13-merging-a-pull-request-on-a-card.md).

## Added

- "CodingAgent follows up only the coding jobs this conversation launched (list shows them). For a job another chat launched, read its pull request on GitHub instead: its failing checks and reviews already wake the chat that launched it, which follows it up." — A run follows up only its own jobs; GitHub's events on a coding job's pull request wake the chat that owns it (.scratch/coding-agents/issues/11-github-events-wake-atlas.md, 12).

## Frontmatter

- `name` is chase-coding-work, Atlas's name for the template's 'engineering-lead-chase': a name that says what it does: the template's name carried its bot's.
- `description` was rewritten: Atlas's says when to load it in the user's words and which sibling is for what (skills/README.md).
