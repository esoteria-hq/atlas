# What changed from the captured text

The text is Twilio's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "[Conversation Intelligence Skill](/.claude/skills/twilio-conversation-intelligence/SKILL.md)" became "Conversation Intelligence Skill (the `twilio-conversation-intelligence` skill)". A link to another imported skill is rewritten to its Atlas name (.scratch/skills-upgrade/spec.md, Copying rules); the plugin's link points into the plugin host's own skill folder (/.claude/skills/), which Atlas doesn't have.
- "[Customer Memory Skill](/.claude/skills/twilio-conversation-memory/SKILL.md)" became "Customer Memory Skill (the `twilio-conversation-memory` skill)". A link to another imported skill is rewritten to its Atlas name (.scratch/skills-upgrade/spec.md, Copying rules); the plugin's link points into the plugin host's own skill folder (/.claude/skills/), which Atlas doesn't have.
- "[ConversationRelay Skill](/.claude/skills/twilio-voice-conversation-relay/SKILL.md)" became "ConversationRelay Skill (the `twilio-voice-conversation-relay` skill)". A link to another imported skill is rewritten to its Atlas name (.scratch/skills-upgrade/spec.md, Copying rules); the plugin's link points into the plugin host's own skill folder (/.claude/skills/), which Atlas doesn't have.
- "[Agent Connect Skill](/.claude/skills/twilio-agent-connect/SKILL.md)" became "Agent Connect Skill (the `twilio-agent-connect` skill)". A link to another imported skill is rewritten to its Atlas name (.scratch/skills-upgrade/spec.md, Copying rules); the plugin's link points into the plugin host's own skill folder (/.claude/skills/), which Atlas doesn't have.
- "[Debugging Skill](/.claude/skills/twilio-debugging-observability/SKILL.md)" became "Debugging Skill (the `twilio-debugging-observability` skill)". A link to another imported skill is rewritten to its Atlas name (.scratch/skills-upgrade/spec.md, Copying rules); the plugin's link points into the plugin host's own skill folder (/.claude/skills/), which Atlas doesn't have.

## Can't-do lines added


## Frontmatter

- `name` is the plugin's own, twilio-conversation-orchestrator, which already starts with the app's name.
