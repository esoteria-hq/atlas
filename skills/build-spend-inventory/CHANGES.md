# What changed from the captured text

The text is the 'build-spend-inventory' skill of Grok Bot's marketplace template haggle-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "1. Ramp cards and bills (live)." → "1. Ramp cards and bills (live; the using-ramp skill)." — Atlas reaches Ramp through its Ramp connection.
- "6. Write the Inventory tab." → "6. Write the Inventory tab (SearchGoogleMethods, then RunGoogleMethod; the using-google skill)." — Atlas writes a Google Sheet through RunGoogleMethod.
- "7. Run the Google Sheets final check before reporting." → "7. Run the `google-sheets-final-check` skill before reporting." — Names the template's final-check skill by its Atlas name.

## Added

- "The vendor database is the Google Sheet the user named, kept in memory with the renewal priority window (default 120 days), who approves sends and the first name that signs vendor emails. With no sheet yet, ask for one, or create one with tabs Inventory, Switch, Renegotiate, Waste." — The template's haggle-setup interview, which isn't imported, asked for these and saved them to the bot's memory; Atlas keeps the user's details in memory.

## Frontmatter

- `name` is build-spend-inventory, Atlas's name for the template's 'build-spend-inventory'.
- `description` is the template's own description of the skill.
