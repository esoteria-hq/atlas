# What changed from the captured text

The text is Twilio's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "[Conversation Orchestrator Skill](/.claude/skills/conversation-orchestrator/SKILL.md)" became "Conversation Orchestrator Skill (the `twilio-conversation-orchestrator` skill)". A link to another imported skill is rewritten to its Atlas name (.scratch/skills-upgrade/spec.md, Copying rules); the plugin's link points into the plugin host's own skill folder (/.claude/skills/), which Atlas doesn't have.
- "[Twilio Conversations (unified stack)](/.claude/skills/conversations/SKILL.md)" became "[Twilio Conversations (unified stack)](/.claude/skills/conversations/SKILL.md) (missing)". The plugin links a skill the capture doesn't hold (a /.claude/skills/ path in the plugin host's skill folder); the link is kept as text and marked missing (.scratch/skills-upgrade/spec.md, Copying rules).

## Can't-do lines added


## Frontmatter

- `name` is the plugin's own, twilio-conversation-intelligence, which already starts with the app's name.
