# What changed from the captured text

The text is the 'watch-x' skill of Grok Bot's marketplace template stalk-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Requires the X connector. If it is not connected, say so once, offer the connect card once," → "Requires the X connector (the using-x-official skill). If it is not connected, say so once, offer its Connect card (AskToConnect) once," — Names Atlas's X connector and its Connect card.
- "2. From X search via the connector:" → "2. From X search (SearchX):" — Names Atlas's X search tool.
- "1. Pull every post from each tracked handle since the last pulse, plus mentions and replies containing the brand terms." → "1. Pull every post from each tracked handle since the last pulse (ListXUserPosts), plus posts and replies containing the brand terms (SearchX)." — Atlas reads a handle's posts and searches public posts; it has no mentions feed.
- "to 4 people. Store in /workspace/dossiers/<competitor>/x-handles" → "to 4 people. Store in dossiers/<competitor>/x-handles" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).
- "/workspace/dossiers/" → "dossiers/" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).

## Added

- "The dossiers are a folder, `dossiers/`, in the Project selected for this work (project_list): one folder per competitor, `_us/` for the user's own company. With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for it." — Grok's bot kept its dossiers in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so dossiers that last live in a Project.

## Can't-do lines added

- Atlas can't do this step yet: X beyond public posts

## Frontmatter

- `name` is competitor-x-watch, Atlas's name for the template's 'watch-x': a name that says what it does: watching competitors' X handles.
- `description` is the template's own description of the skill.
