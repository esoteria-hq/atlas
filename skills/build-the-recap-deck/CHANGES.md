# What changed from the captured text

The text is the 'Build the recap deck' skill of Grok Bot's marketplace template echo, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Show the full text of every slide in chat first, then build the deck file." → "Show the full text of every slide in chat first, then build the deck file by the `slides` skill, with their template deck as its start file when they gave one." — The slides skill is Atlas's deck workflow (Grok Bot's own), which builds each slide on a layout of the start deck; starting from the user's deck keeps its brand.

## Added

- "The slide text is the outline of the `slides` skill: stop there for their yes before you build, and its look and storyboard stops follow. Only their own words, such as "just make it", skip them; never tell a Subagent that they saw the text when they didn't." — Asked for an EBR and a recap deck, Atlas built each in one shot, telling the Subagent "This is a one-shot build: no outline approval" and that the user had already seen the slide text, though the user never asked for one shot (PR #262's run); the outline is the user's to approve, by the `slides` skill.
- "The recaps folder is a folder, `recaps/`, in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept the recaps folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a recaps folder that lasts lives in a Project.

## Can't-do lines added

None: the `slides` skill builds a deck on its template's layouts, with charts and speaker notes.

## Frontmatter

- `name` is build-the-recap-deck, Atlas's name for the template's 'Build the recap deck', in kebab-case.
- `description` is the template's own description of the skill.

## Merged: echo's `Share the approved recap`

Kept the record of what went out (date and recipients, for the Friday roundup) and the word-for-word, named-recipients rule; the send itself goes on DraftExternalMessage's card.

## Added

- "When they want it sent, the version that goes out is the one they approved, word for word, to the recipients they named: DraftExternalMessage puts it on its review card and it goes only from there. Once it has gone, write down that it went out, the date, and who it went to, next to the dated recap, so the Friday roundup can tell sent from still sitting." — The merged skill's record of what went out, its date and recipient, which the manifest keeps; its word-for-word rule and named recipients go with the send.

## Not taken

- "Nothing leaves until they say yes to that exact version. A "looks good" on a draft is not a yes to sending it." — A send goes on Atlas's review card, not on a yes in the conversation.
- "Slack: post the recap in the channel they name with the deck attached, short enough to read without expanding. Show the message text first." — Sending is Atlas's card flow (DraftExternalMessage's card shows the message).
- "Gmail: save it as an unsent draft with the subject line, the note body, and the deck attached, then say plainly that it is sitting in drafts and nobody has it yet." — Sending is Atlas's card flow; meeting-write-up covers a recap saved as a draft.
- "Notion or Google Drive: save it where they keep the others, name it with the company and the date, and hand back the link." — The manifest keeps only the sent record.
- "Nothing connected is fine. Hand back the text and the file shaped for the route they picked, so they can send it in one paste." — The manifest keeps only the sent record.
- "never send to the other side of the table on a routine." — Every send goes on Atlas's card, on a routine as anywhere else.
