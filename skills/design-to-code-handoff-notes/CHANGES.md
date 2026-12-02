# What changed from the captured text

The text is the 'Design to code handoff notes' skill of Grok Bot's marketplace template figma-bro, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Inputs: a spec you already wrote or a frame," → "Inputs: a spec you already wrote (the `frame-to-build-spec` skill) or a frame (ReadFigmaFile)," — Names the sibling that writes the spec and Atlas's Figma read.
- "5. Pull in the motion rows when the frame has prototype interactions," → "5. Pull in the motion rows (the `motion-and-prototype-notes` skill) when the frame has prototype interactions," — Names the sibling that writes the motion rows.
- "When Linear is connected, offer one draft issue per open question. When Slack is connected, offer to post the note to the channel the engineers read. Neither goes out without an explicit yes." → "When Linear is connected, offer one issue per open question, filed with CreateLinearIssue for the ones the user picks. When Slack is connected, offer to post the note to the channel the engineers read; it goes out only through DraftExternalMessage's review card." — Atlas files an issue the user asked for without another confirmation and posts to a channel only through the send's review card, not on a yes in the chat.
- "Save under design handoff." → "Save it in `design-handoff/`, the folder the `frame-to-build-spec` skill keeps in the Project selected for this work, with the frame name and the date." — figma bro kept its handoff notes in its own folder; files that last across Atlas's runs live in a Project, beside the specs.

## Added

- "When the user wants it built, the note is the brief: hand it to a coding job (CodingAgent launch on the Repository, with the frame's export in images; the `code-changes` skill)." — A frame becomes code through a coding job (.scratch/coding-agents/spec.md, user story 62).

## Frontmatter

- `name` is design-to-code-handoff-notes, Atlas's name for the template's 'Design to code handoff notes', in kebab-case.
- `description` was rewritten: Atlas's says when to load it in the user's words and which sibling is for what (skills/README.md).
