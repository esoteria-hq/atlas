# What changed from the captured text

The text is the 'crm-update-proposal' skill of Grok Bot's marketplace template call-follow-ups, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Apply exactly the approved rows, then confirm" → "Apply exactly the approved rows with EditCrmRecord, then confirm" — EditCrmRecord is Atlas's tool for a deal or person in the user's CRM.
- "Only after an explicit yes in this conversation." → "Apply when the user asked for the CRM to be updated, or names the rows to apply; a run the user didn't start, such as a routine's, shows the diff and stops." — Atlas's route for a CRM edit (docs/adr/2026-10-15-atlas-edits-crm-records-without-a-card.md): a user's request to update the record authorizes it, with no card; the template's own approval habit of a yes typed in the conversation is replaced (spec.md, Approvals).

## Frontmatter

- `name` is crm-update-proposal, Atlas's name for the template's 'crm-update-proposal'.
- `description` is the template's own description of the skill.
