# What changed from the captured text

The text is the 'read-the-mail' skill of Grok Bot's marketplace template stalk-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "If a teammate identity bot holds the inbox, send AUTH REQUEST need forward-thread with details "all messages since <timestamp>, summaries with subject, sender, date, and any offer or launch" and read the AUTH RESULT on a later turn. Otherwise list messages myself." → "List its messages through the AgentMail connection (the using-agentmail skill)." — Atlas has no teammate bots; it reads the research inbox through the AgentMail connection.
- "If the user explicitly instructs a specific reply in chat, send exactly that" → "If the user explicitly instructs a specific reply, send exactly that through its send card" — A reply goes out through its review card in Atlas.
- "Append to /workspace/dossiers/<competitor" → "Append to dossiers/<competitor" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).
- "/workspace/dossiers/" → "dossiers/" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).

## Added

- "The dossiers are a folder, `dossiers/`, in the Project selected for this work (project_list): one folder per competitor, `_us/` for the user's own company. With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for it." — Grok's bot kept its dossiers in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so dossiers that last live in a Project.

## Frontmatter

- `name` is competitor-mail-read, Atlas's name for the template's 'read-the-mail': a name that says what it does: reading the mail a competitor sends the research identity.
- `description` is the template's own description of the skill.
