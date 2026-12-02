# What changed from the captured text

The text is the 'site-audit' skill of Grok Bot's marketplace template website-ops, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "REPO, SITE, BUILD, and the page list from /workspace/site-audit/state.md. The production URL the user gave." → "REPO, SITE, BUILD, ACCOUNTS and the page list from `site-audit/state.md` in the Project selected for this work (project_list), or from the user when it isn't there yet; write what they tell you there. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it. The production URL the user gave." — Grok's bot kept its setup state in its own folder, filled by the template's setup skill, which isn't imported; an Atlas task's folder is its own, so state that lasts lives in a Project.
- "Artifacts go under /workspace/site-audit/<date>/." → "Artifacts go under `site-audit/<date>/` beside it." — The audit's files live in the same Project folder as its state.
- "The platform's own interface in my browser," → "The platform's own interface in the cloud computer's browser," — Atlas reads a signed-in platform in the cloud computer's browser.
- "columns validated per connect-accounts," → "columns validated per read-dashboards-without-a-connector," — The template's connect-accounts is merged into Atlas's read-dashboards-without-a-connector.
- "ask once for a sign in on my computer," → "ask once for the user to sign in on the cloud computer (Take over, RequestTakeOver)," — The user signs in to a site on the cloud computer's screen through Take over and hands back.
- "Read the most recent /workspace/site-audit/<date>/findings.json." → "Read the most recent `site-audit/<date>/findings.json`." — The audit's files live in the Project folder.
- "Write /workspace/site-audit/<date>/findings.json with one record per finding," → "Write `site-audit/<date>/findings.json` with one record per finding," — The audit's files live in the Project folder.
- "with ship-a-change." → "with ship-a-site-change." — Atlas's name for the template's ship-a-change.

## Frontmatter

- `name` is site-audit, Atlas's name for the template's 'site-audit'.
- `description` was rewritten: The template's weekly routine doesn't come with the skill; the user sets up a routine by asking.
