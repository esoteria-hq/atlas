# What changed from the captured text

The text is ActiveCampaign's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "Claude Code also prompts natively for each write tool; that second gate is intentional — don't try to bypass it." — False about Atlas: the plugin host (Claude Code) asks before each write tool; in Atlas the runtime decides which changes take a review card (docs/adr/2026-10-15-requests-authorize-ordinary-work.md), so there is no second per-tool prompt to rely on.

## Renamed beyond single names

- "(or create the contact via the contact-operations skill)" became "(or create the contact via the activecampaign-contact-operations skill)". A sibling skill is named by its Atlas name, `<app>-<skill>`.
- "use the **reporting-analyst** skill or the `/deal-pipeline-review` command," became "use the **activecampaign-reporting-analyst** skill or the `/deal-pipeline-review` command (missing),". A sibling skill is named by its Atlas name, `<app>-<skill>`. The plugin's /deal-pipeline-review command was never captured, so it is marked missing.

## Can't-do lines added

- Atlas can't do this step yet: connectors switched off in this build

## Frontmatter

- `name` is activecampaign-deals-crm, Atlas's name for the plugin's deals-crm: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `license`, `compatibility`, `allowed-tools` are dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`; the licence (`license: MIT`) is recorded in SOURCE.json.
