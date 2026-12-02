# What changed from the captured text

The text is the 'Draft the fix' skill of Grok Bot's marketplace template ai-search-visibility, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Never submit, post, or publish it yourself." → "Don't submit, post, or publish it unless the user asks you to; then it goes out only on that action's card (a website send through a computerUse Subagent with Task, which proposes its button with ProposeElementClick)." — In Atlas, the user's request authorizes the send, and a website send goes out on its click-only card. Only a computerUse Subagent holds ProposeElementClick (see "Browser steps go to a computerUse Subagent").
- "Save the draft under the visibility folder and attach it." → "Save the draft in a `visibility/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it. Publish it to the chat (PublishFile)." — Grok's bot kept its visibility folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so captures that last live in a Project. Atlas attaches a file to the chat by publishing it.

## Browser steps go to a computerUse Subagent

- Since 1 Nov the run that loads this skill, the chat or a routine run, never clicks, types or scrolls in the browser: every browser step goes to a computerUse Subagent through Task, and only that Subagent holds ProposeElementClick, so a click card it proposes waits in the chat for the user (atlas/harness/delegating_prompt.py, the Screen rule; atlas/tools/offered_toolsets.py, drives_the_screen). The template's bot worked its own browser ("my browser"), and Atlas's first import had the reader work the cloud computer's browser and put buttons on ProposeElementClick cards itself, so those lines now hand that step to a computerUse Subagent through Task, which proposes the click. Each such line is listed under Replaced or Added.

## Frontmatter

- `name` is draft-the-fix, Atlas's name for the template's 'Draft the fix', in kebab-case.
- `description` was rewritten: The template's description didn't say which fix list; Skill finds a skill by its description.
