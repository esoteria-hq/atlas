# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- Each link to a Muse connector doc, `[<App>](/opt/hatch/connectors/<app>/CONNECTOR.md)`, became "<App> (the using-<app> skill)", naming Atlas's connector guide for that app (mapping table: CONNECTOR.md links → the using-<app> guide), or that guide marked (missing) where Atlas has no connector for the app.
- Each link to another Muse skill, `[<Title>](/opt/muse/skills/<name>/SKILL.md)`, became "the <name> skill", marked (missing) where Atlas doesn't bundle that skill (spec, Copying rules).
- "whether a form service or a Muse artifact" became "whether a form service or an Atlas artifact". "Muse" → "Atlas" with its article.
- "- A Muse app (`artifact.create_web_fullstack`)" became "- An Atlas app (`artifact.create_web_fullstack`)". "Muse" → "Atlas" with its article.

## Can't-do lines added

- Atlas can't do this step yet: apps that save data

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured skill.yaml description, renamed by the table; Muse's `include_in_prompt` and other skill.yaml fields are dropped. It was rewritten later; Replaced gives it as it is now.
- "Send the respondent link to people with `DraftExternalMessage`." — In SKILL.md: Names Atlas's send tools; under the developer's approvals decision the line describes the tools rather than a card rule (audit-muse form-design 3).

## Replaced

- "- Google Forms (the `using-google-forms` skill (missing)) for building, editing and publishing a form and reading its responses." → "- Google Forms (the `using-google` skill, through `SearchGoogleMethods`) for building and editing a form and reading its responses." — In SKILL.md: SearchGoogleMethods covers Google Forms (audit-muse form-design 1).
- "- A shared Atlas page saves nothing visitors enter, so it cannot collect responses." → "- An Atlas page (`WriteDocument` with an `.html` file) opens only as a preview beside the chat, so it can't collect responses." — In SKILL.md: Atlas pages aren't shared: they open only as a sealed preview beside the chat (PublishFile, WriteDocument) (audit-muse form-design 2).
- "If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "If nothing here fits, offer an app on the Connectors page with `AskToConnect`; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — In SKILL.md: Atlas can't set up or build a connector from the chat; an app is connected on the Connectors page (AskToConnect) and a hosted MCP server is added there under Custom MCP connections (audit-muse X1).

## Replaced

- "Design or revise a form or survey with clear questions, a tested respondent path and responses read correctly, whichever tool builds it." → "When the user wants a form, survey, questionnaire, sign-up sheet or feedback form made or changed, in Google Forms, Typeform or elsewhere, or wants its responses read and summed up, read this before you write the questions or build anything." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
