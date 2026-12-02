# What changed from the captured text

The text is the 'draft-vendor-counter' skill of Grok Bot's marketplace template haggle-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "If not, run score-savings-opportunity first." → "If not, run the `score-savings-opportunity` skill first." — Names the skill by its Atlas name.
- "## Voice rules (from memory, apply all)" → "## Voice rules (apply all)" — The rules are written out below; the template's memory they came from doesn't come with the skill.
- "This skill produces a draft. Sending it anywhere, including to another agent or a colleague for review, is a send and needs the operator's explicit go for that specific message. If unsure, it is not a go." → "This skill produces a draft. Sending it anywhere, including to a colleague for review, is a send: when the operator asks for it, DraftExternalMessage puts that exact message on its review card, and it goes only from there. If unsure whether they asked, it is not a go." — A send goes on Atlas's card for that send (.scratch/template-skills/spec.md, Approvals). Atlas has no other agents to send a draft to.

## Frontmatter

- `name` is draft-vendor-counter, Atlas's name for the template's 'draft-vendor-counter'.
- `description` is the template's own description of the skill.
