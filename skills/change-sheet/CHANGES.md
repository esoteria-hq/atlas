# What changed from the captured text

The text is the 'Change sheet' skill of Grok Bot's marketplace template apple-search-ads-review, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "You never touch the ad account." → "This skill doesn't touch the ad account." — Atlas can make a change in the ad account when the user asks, on its card (the line added under Rules); this skill itself only writes the sheet.
- "Save under the Apple Search Ads folder as the change list." → "Save it as the change list in an `apple-search-ads/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Added

- "If the user asks you to make a change in the ad account yourself, hand it to a computerUse Subagent through Task in the cloud computer's browser (the user signs in with Take over, RequestTakeOver); the Subagent puts the button that saves the change on a ProposeElementClick card they approve in the chat, so tell them it's there: a bid, budget or status change spends their money." — Atlas applies a change in an ad account only when the user asks, and a change to spend, a bid, a budget or a campaign's status spends their money, so the button that saves it goes on a ProposeElementClick card the user approves (skills/advertising-campaigns/SKILL.md; .scratch/template-skills/spec.md, Approvals). Only a computerUse Subagent holds ProposeElementClick (see "Browser steps go to a computerUse Subagent").

## Browser steps go to a computerUse Subagent

- Since 1 Nov the run that loads this skill, the chat or a routine run, never clicks, types or scrolls in the browser: every browser step goes to a computerUse Subagent through Task, and only that Subagent holds ProposeElementClick, so a click card it proposes waits in the chat for the user (atlas/harness/delegating_prompt.py, the Screen rule; atlas/tools/offered_toolsets.py, drives_the_screen). The template's bot worked its own browser ("my browser"), and Atlas's first import had the reader work the cloud computer's browser and put buttons on ProposeElementClick cards itself, so those lines now hand that step to a computerUse Subagent through Task, which proposes the click. Each such line is listed under Replaced or Added.

## Frontmatter

- `name` is change-sheet, Atlas's name for the template's 'Change sheet', in kebab-case.
- `description` was rewritten: The template's didn't name Apple Search Ads, the bulk sheet it writes.
