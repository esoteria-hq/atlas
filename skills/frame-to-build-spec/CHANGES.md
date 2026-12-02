# What changed from the captured text

The text is the 'Frame to build spec' skill of Grok Bot's marketplace template figma-bro, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Read the layer tree rather than the picture when the file is connected." → "Read the layer tree (ReadFigmaFile on the file and node) rather than the picture when the file is connected." — Names Atlas's Figma read.
- "say so in one line and offer the motion notes rather than burying the transitions in the spec." → "say so in one line and offer the motion notes (the `motion-and-prototype-notes` skill) rather than burying the transitions in the spec." — Names the template's motion notes skill by its Atlas name (imported by coding agents ticket 15).
- "Attach the spec here. When Notion or Slack is connected, offer to file it or post it where the team reads, and send nothing without a yes." → "Attach the spec to your reply (PublishFile, then the file on a MEDIA: line). When Notion or Slack is connected, offer to file it or post it where the team reads: a Notion page the user asks for is filed with CreateNotionPage, and a Slack post goes out only through DraftExternalMessage's review card." — Atlas files a page the user asked for without another confirmation and posts to a channel only through the send's review card, not on a yes in the chat.
- "Save under design handoff with the frame name and the date." → "Save it in `design-handoff/` with the frame name and the date. The design handoff folder is a folder, `design-handoff/`, in the Project selected for this work (project_list), holding the dated specs, audits and build sheets. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — figma bro kept its specs and audits in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Added

- "Style names come from ListFigmaFileItems (kind styles); Atlas's Figma read gives a value bound to a variable its resolved value and the variable's id, not its name, so ask for a token export when the names matter." — Atlas reads Figma through its REST API, which names styles but not variables.

## Can't-do lines added

- Atlas can't do this step yet: Figma's own MCP tools

## Frontmatter

- `name` is frame-to-build-spec, Atlas's name for the template's 'Frame to build spec', in kebab-case.
- `description` is the template's own description of the skill.
