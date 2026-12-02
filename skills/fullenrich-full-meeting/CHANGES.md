# What changed from the captured text

The text is FullEnrich's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- The short word for a sales representative, the vendor's word for a team's salespeople, became "salespeople" (once). Atlas's words call the person Atlas works for the user and never use that short word (tests/harness/test_the_user_in_model_words.py); here it means a team's salespeople, so it becomes the plain word for the role.

## Can't-do lines added

- Atlas can't do this step yet: connectors switched off in this build

## Frontmatter

- `name` is fullenrich-full-meeting, Atlas's name for the plugin's full-meeting: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
