# What changed from the captured text

The text is Google Slides's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Can't-do lines added

- Atlas can't do this step yet: Google's MCP bridge tools

## Frontmatter

- `name` stays google-slides: the plugin's name for the skill already starts with the app's.

## Merged: wtd's "Deck QA standards"

Its date-order and aspect-ratio checks come in as the section "Before handing a deck over", as
decided; the template line is one team's. SOURCE.json's entry marked `merged` names the template,
its creator and the file it fed.

## Added

- "On every new deck and every edit pass, besides the layout lints:" — introduces the checks; this skill's layout lints already catch overlaps and text off the slide.
- "Any events, cities, matches, or timeline content must be in chronological date order." — "Date order", as captured.
- "When resizing photos or images, preserve aspect ratio: never stretch or distort. Crop or letterbox if needed; do not squash or elongate." — "Photos / images", as captured.

## Not taken

- "**Template:** Copy the team's current GTM branded deck template (fill in the live template file ID)." — one team's template.
- "**Titles:**", "**Layout:**", "**Template leftovers:**" and "**In-bounds text:**" — this skill's `text_overflow`, `overlap`, `off_slide` and `empty_placeholder` lints and its look at each slide already cover them.
- "## Before Done vs Outstanding to the owner" — the bot's own report format.
