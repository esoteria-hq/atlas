# What changed from the captured text

The text is the 'proto-codebase' skill of Grok Bot's marketplace template proto-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Builds <home>/ui-map.md, where every brief, mock, and review starts. Rebuild when ui_map_age_days passes 14." → "Builds `ui-map.md` in the Project selected for this work, where every brief, mock, and review starts. Rebuild when the map is over 14 days old. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — The template's bot kept its files in its own home folder, and proto.py tracked the map's age; files that last across Atlas's runs live in a Project (.scratch/template-skills/spec.md, Unit of import).
- "With the GitHub connection, in order:" → "With the GitHub connection (the `source-control` skill's reads, without a checkout), in order:" — Names Atlas's GitHub reads.
- "No GitHub tools: CloudAgent launch on the repo with "Read this repo, change nothing, commit nothing, and reply with a UI map" plus the list below, then save its reply." → "No GitHub tools: CodingAgent launch on the Repository with "Read this repo, change nothing, commit nothing, and reply with a UI map" plus the list below, then save its report (the last line of CodingAgent dump)." — A coding job is Atlas's hand-off; a job that commits nothing opens no pull request, and its report is the last line of its transcript.
- "With an app URL, open it in my browser, browser_take_screenshot each main screen, and copy the files to <home>/screens/. Logins are shared with the user's other bots, so never sign out or switch accounts without asking. Not signed in: request_box_help, "Take control and sign in. I never see your password."" → "With an app URL, open it in the cloud computer's browser, take a Screenshot of each main screen (publish false), and copy the files to `screens/` in that Project. Logins there are the user's, so never sign out or switch accounts without asking. Not signed in: follow the `sign-in` skill (a Vault login with FillVaultLogin, else RequestTakeOver: "Take control and sign in. I never see your password.")" — Atlas's browser is the cloud computer's and its screenshot tool is Screenshot; Atlas has no other bots sharing its logins; the template's Take over is RequestTakeOver, after a Vault login.

## Frontmatter

- `name` is proto-codebase, Atlas's name for the template's 'proto-codebase'.
- `description` was rewritten: Atlas's says when to load it in the user's words and which sibling is for what (skills/README.md).
