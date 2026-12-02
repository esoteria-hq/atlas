# What changed from the captured text

The text is the 'research-alternatives' skill of Grok Bot's marketplace template haggle-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "If usage is Unknown, ask the owner via a drafted DM (see the colleague DM rules in memory) before researching." → "If usage is Unknown, ask the owner in a drafted DM before researching: give enough commercial context to answer without knowing the renewal (the vendor, the window, what you pay or are licensed for, why the number matters), and leave vendor-outreach status out of it. When the user asks you to send it, DraftExternalMessage puts it on its review card and it goes only from there." — The colleague DM rules lived in the template's own memory, which doesn't come with the skill; they are written out here from it. A send goes on Atlas's card for that send (.scratch/template-skills/spec.md, Approvals).

## Frontmatter

- `name` is research-alternatives, Atlas's name for the template's 'research-alternatives'.
- `description` is the template's own description of the skill.
