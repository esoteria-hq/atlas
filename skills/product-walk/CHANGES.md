# What changed from the captured text

The text is the 'product-walk' skill of Grok Bot's marketplace template startup-qa-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Used by setup, "walk the product", and morning-product-walk." → "Used for "walk the product", and by a morning walk routine the user set up." — The template's setup skill and morning-product-walk routine don't come with the skill; the user sets up a routine by asking.
- "The check in test-account first." → "The check in qa-test-account first." — test-account is qa-test-account in Atlas.
- "1. The check in test-account." → "1. The check in qa-test-account." — test-account is qa-test-account in Atlas.

## Added

- "Run every `qa.py <command> <arguments>` below with RunSkillHelper: name product-walk, entrypoint scripts/qa.sh, and the command and its arguments as arguments. scripts/qa.sh runs scripts/qa.py with its state in ~/startup-qa on the cloud computer, so the settings, surface map, findings and decisions carry from one walk to the next." — Grok's bot installed qa.py into its own folder from the qa-scripts skill's code block and ran it with python3; in Atlas the helper ships in product-walk's scripts and runs through RunSkillHelper, which copies it into a fresh folder each call, so the wrapper keeps its state in one place.

## Moved: `scripts/qa.py`

The code block of the template's 'qa-scripts' skill, its bytes unchanged, is `scripts/qa.py`; the steps that ran it from the bot's folder run it with RunSkillHelper.

## Written by Atlas: `scripts/qa.sh`

qa.py keeps its state beside itself unless QA_HOME names a folder, and RunSkillHelper runs a helper from a fresh copy each call, so this wrapper points QA_HOME at ~/startup-qa on the cloud computer and runs qa.py unchanged.

## Frontmatter

- `name` is product-walk, Atlas's name for the template's 'product-walk'.
- `description` was rewritten: the template's didn't say what a walk checks for; Skill finds a skill by its description.
