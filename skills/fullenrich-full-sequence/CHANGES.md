# What changed from the captured text

The text is FullEnrich's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "ask the user to reconnect their sequencer in their agent settings." became "ask the user to reconnect their sequencer with the Connect card.". The user reconnects an app in Atlas through the Connect card (AskToConnect), not in agent settings (mapping table: AuthenticateMcpServer, plugin connect card).
- "using Claude's interactive visuals" became "using Atlas's interactive visuals". The plugin host's agent is Atlas here; Atlas has no interactive visuals in replies yet, so the step is marked and the text's own Markdown fallback applies.

## Can't-do lines added

- Atlas can't do this step yet: widgets in replies

## Frontmatter

- `name` is fullenrich-full-sequence, Atlas's name for the plugin's full-sequence: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
