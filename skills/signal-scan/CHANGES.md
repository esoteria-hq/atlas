# What changed from the captured text

The text is the 'signal-scan' skill of Grok Bot's marketplace template signal-prospector, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "The `monday-signal-digest` routine, or on demand" → "A weekly signal routine the user set up, or on demand" — The template's monday-signal-digest routine doesn't come with the skill; the user sets up a routine by asking.
- "2. Product data (Mixpanel or CRM product fields):" → "2. Product data (CRM product fields, a product analytics export the user sends, or PostHog or Amplitude when the user has connected one; Atlas has no Mixpanel connector):" — Atlas has no Mixpanel connector; PostHog and Amplitude come as hosted connectors, and an export works without either.
- "3. Public web: job postings mentioning our category or adjacent tools," → "3. Public web (WebSearch, WebFetch, and the job-post lookups of the using-atlas-lookups and using-theirstack skills): job postings mentioning our category or adjacent tools," — Names Atlas's routes to the public web and to job postings.
- "4. Public posts (X, if connected):" → "4. Public posts (X, if connected: SearchX and ListXUserPosts):" — Names Atlas's X tools.
- "Attach each row to its account's running signal history in memory (keep the last 90 days)." → "Attach each row to its account's running signal history (keep the last 90 days): a file, `signals/<account>.md`, in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept the history in its own memory, which every run of the bot shares; a 90-day log of rows is a file, and a file that lasts across chats lives in a Project.

## Frontmatter

- `name` is signal-scan, Atlas's name for the template's 'signal-scan'.
- `description` is the template's own description of the skill.

## Description

- `description` rewritten in Grok Bot's built-in pattern (the moment, what it comes before, the neighbouring skill by name): the template's line said what it does, not when, and called the user "the owner"; it now says it covers many accounts and account-signals-refresh one, the developer's decision (2026-11-04, .scratch/verification-2026-11-03/phase-d/decisions.md; issue 64).
