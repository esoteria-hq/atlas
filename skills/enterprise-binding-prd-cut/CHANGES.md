# What changed from the captured text

The text is the 'enterprise binding PRD cut' skill of Grok Bot's marketplace template pm-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: enterprise binding PRD cut description: >- Use when a PM bot must turn a vague product ask into a binding, dated PRD cut with proof-typed ACs that unlock Eng and QA — for staff/senior IC ship loops. Standalone; Eng/QA are importer-named roles. ---" — The captured text carried its own frontmatter; the package's SKILL.md has Atlas's.

## Replaced

- "Eng may not open a cloud agent until that cut exists." → "Eng may not start a coding job until that cut exists." — Atlas's coding hand-off is a coding job.
- "Use teammate names from getting-started memories when set; never hardcode org-specific bot names or private paths." → "Use their names from memory when set; never hardcode org-specific names or private paths." — Atlas has no teammate bots and the template's getting-started isn't imported (.scratch/template-skills/spec.md).
- "“do not start Cloud Agent until APPROVED.”" → "“do not start a coding job until APPROVED.”" — Atlas's coding hand-off is a coding job.
- "- Writing code or driving cloud agents." → "- Writing code or driving coding jobs." — Atlas's coding hand-off is a coding job.

## Added

- "each message to a person goes through its review card (DraftExternalMessage);" — Atlas sends on the user's behalf only through the send's card.

## Frontmatter

- `name` is enterprise-binding-prd-cut, Atlas's name for the template's 'enterprise binding PRD cut', in kebab-case.
- `description` was rewritten: the template's addressed a PM bot; Atlas's says when to load it in the user's words and which sibling is for what (skills/README.md).
