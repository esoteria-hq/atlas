# What changed from the captured text

The text is the 'watch-on-x' skill of Grok Bot's marketplace template sell-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "then X search for the company and each contact plus the company." → "then X search (SearchX) for the company and each contact plus the company." — Names Atlas's X search tool.
- "In chat, one widget: each candidate with bio, followers, last post date, and evidence, pre-checking only handles linked from their domain." → "In chat, one question with SendToUser (type widget): each candidate with bio, followers, last post date, and evidence, proposing only handles linked from their domain." — Atlas asks the user a question with SendToUser (type widget), which offers answers to tap rather than a checklist widget.
- "Save confirmed handles in the account file with the date," → "Save confirmed handles on the company's or the person's Rolodex page (ReadRolodexFile, then UpdateRolodex (action write)) with the date," — Grok's bot kept handles in its own account files; Atlas keeps what it knows about the user's people and companies on their Rolodex pages.
- "Posts newer than the last post id per handle, about $0.005 a post:" → "Posts newer than the last post id per handle (ListXUserPosts), each read counted against the user's own X API plan:" — Atlas reads X through the user's own X app on their plan, not at Grok's per-post price.
- "Update the X line under Last checks. Off: skip X silently." → "Record each handle's last post id: with UpdateRoutineProgress in a routine run, and on the handle's Rolodex page otherwise. X not connected, or the user said not to watch it: skip X silently." — Grok's bot kept its last checks and its X switch in its own setup file; a routine run keeps its cursor in UpdateRoutineProgress, and people's details live in the Rolodex.

## Frontmatter

- `name` is watch-on-x, Atlas's name for the template's 'watch-on-x'.
- `description` was rewritten: the template's ("Use to find X handles, give follow links, and read posts.") named neither whose handles nor why; Skill finds a skill by its description, and the template's bot didn't need to.
