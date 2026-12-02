# What changed from the captured text

The text is the 'Build the account list' skill of Grok Bot's marketplace template account-book, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Past roughly 25 accounts, say plainly that the Monday check takes longer and gets noisier, and offer to tier it: accounts checked every week and accounts checked once a month. Keep the tier in the row so both routines can read it." → "Past roughly 25 accounts, say plainly that a weekly signals check (a routine the user sets up by asking) takes longer and gets noisier, and offer to tier it: accounts checked every week and accounts checked once a month. Keep the tier in the row so every routine can read it." — The template's Monday check and monthly routine don't come with the skill; the user sets up a routine by asking.
- "Save the list and the account files under accounts." → "Save the list and the account files in the Project selected for this work (project_list): the list as `accounts/account-list.md`, one file per account as `accounts/<company>.md`. With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for them." — Grok's bot kept its accounts folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Added

- "Look each company up in the Rolodex first (SearchRolodex): its page may already hold the domain, the person they deal with and the last touch." — Atlas keeps the user's people and companies in the Rolodex, which often answers the row before any web search.

## Frontmatter

- `name` is build-the-account-list, Atlas's name for the template's 'Build the account list', in kebab-case.
- `description` is the template's own description of the skill.
