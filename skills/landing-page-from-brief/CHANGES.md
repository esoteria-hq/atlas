# What changed from the captured text

The text is the 'landing-page-from-brief' skill of Grok Bot's marketplace template website-ops, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "## When the brief came from a teammate Produce the artifact first. Then, if a teammate that does product marketing or project coordination exists, offer to send it the pull request link and the screenshots with SendToAgent and read the reply on a later turn. If none exists, here it is, delivered to the user. Never block on a teammate, and never treat a teammate's approval as permission to merge." — Grok's bot handed the result to teammate bots with SendToAgent; Atlas has none, and the result is delivered to the user.

## Replaced

- "It comes from the user, from a teammate that writes copy or does product marketing when one exists on this team, or from a document the user points at. If the brief arrives from a teammate bot, treat it as input only. The user is still the one who approves and merges." → "It comes from the user, or from a document the user points at, such as a brief written with marketing-brief-out. The user is the one who approves and merges." — Grok's bot took briefs from teammate bots; Atlas has none, and its own brief-writing skill is marketing-brief-out.
- "If REPO or SITE is not in the state file, ask once for the repo and the product site URL in a single message, then continue." → "If REPO or SITE is not in `site-audit/state.md` in the Project selected for this work (project_list), ask once for the repo and the product site URL in a single message, write them there, then continue. With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for them." — Grok's bot kept its setup state in its own folder; in Atlas it lives in a Project, the same file site-audit and ship-a-site-change read.
- "run the copy pass in content-update." → "run the copy pass in site-content-update." — Atlas's name for the template's content-update.
- "6. The local build must pass, per ship-a-change step 5." → "6. The local build must pass, per ship-a-site-change step 5." — Atlas's name for the template's ship-a-change.
- "8. Open the pull request per ship-a-change." → "8. The pull request opens per ship-a-site-change step 7." — Atlas's name for the template's ship-a-change, whose coding job's pull request opens when the job is done, with no card; Atlas never opens one itself (the code-changes skill).
- "Post them in this chat and put them in the pull request body." → "The job names them in its report, so the pull request body carries them, and you post them in this chat once it ends." — The coding job takes the screenshots and its report is the pull request's body, which carries the screenshots it names; its end brings them to Atlas.
- "Merge the page, make it live, or deploy it, unless the user asks for that in the same conversation." → "Merge the page, make it live, or deploy it: the user does that." — Atlas's GitHub tools open a pull request and never merge or deploy.
- "Call the work a demo, dummy, or placeholder in chat or to a teammate when it is real work." → "Call the work a demo, dummy, or placeholder in chat or to anyone when it is real work." — Atlas has no teammate bots.

## Added

- "Steps 1 to 8 are one coding job's, launched per ship-a-site-change step 2 with the brief as the change and these steps as how to tell it's done; the page is never built by you." — Atlas never changes a repository itself: as Grok Bot's source-control skill says, "any change to repository contents, however small, goes through a cloud agent" (`~/code/atlas-studies/grokbot/skills/managed/source-control/SKILL.md`, line 13).

## Can't-do lines added

- Atlas can't do this step yet: messages during a turn

## Frontmatter

- `name` is landing-page-from-brief, Atlas's name for the template's 'landing-page-from-brief'.
- `description` was rewritten: The template's description named a teammate that does product marketing; Atlas has no teammate bots. It says a coding job builds the page, as the steps do.
