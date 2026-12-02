# What changed from the captured text

The text is Twilio's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "**Multi-channel conversations with history:** `twilio-conversations-api`" became "**Multi-channel conversations with history:** `twilio-conversations-api` (missing)". The plugin names a skill the capture doesn't hold; the name is kept as text and marked missing (.scratch/skills-upgrade/spec.md, Copying rules). The captured classic Conversations skill is `twilio-conversations-classic-api`.

## Can't-do lines added


## Frontmatter

- `name` is the plugin's own, twilio-whatsapp-send-message, which already starts with the app's name.
