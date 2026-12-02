# What changed from the captured text

The text is the 'swe-bot-test' skill of Grok Bot's marketplace template seed-a91e4c, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: swe-bot-test description: >- /swe-bot-test: verify that a code change works as expected before it is merged. ---" — The captured text carried its own frontmatter; the package's SKILL.md has Atlas's.

## Replaced

- "# swe-bot-test" → "# Test before merge" — The heading named the template's slash command.
- "- Run any existing tests or create ones to verify that the code change works as expected." → "- Have the coding job run any existing tests or create ones to verify that the code change works as expected (CodingAgent reply to the job that made the change)." — Code and tests are a coding job's work; a follow-up keeps its branch.
- "- Q/A the code change using computer use tools." → "- Q/A the code change in the cloud computer's browser, with a Screenshot of each step and a RecordScreen clip (the `evidence-media` skill)." — Atlas's own screen tools on the cloud computer.

## Added

- "Test output and the steps walked go in the job's report, which is its pull request's body; screenshots and recordings go to the user with the result." — Atlas's server opens a coding job's pull request from its report; Atlas has no public link for a picture to put in it.

## Can't-do lines added

- Atlas can't do this step yet: short-lived public links

## Frontmatter

- `name` is test-before-merge, Atlas's name for the template's 'swe-bot-test': a name that says what it does: the template's name carried its bot's.
- `description` was rewritten: the template's named its bot's slash command; Atlas's says when to load it in the user's words and which sibling is for what (skills/README.md).
