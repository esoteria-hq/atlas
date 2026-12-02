# What changed from the captured text

The text is the 'contact-ranking' skill of Grok Bot's marketplace template signal-prospector, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "and, if Clay or the public web supports it," → "the people on the company's Rolodex page (SearchRolodex), and, if Clay (the using-clay skill) or the public web supports it," — Atlas keeps the people the user already knows at an account in the Rolodex; Clay is reached through its connector guide.
- "Otherwise ask Hunter to find and verify;" → "Otherwise ask Hunter to find and verify (the using-hunter skill);" — Names Atlas's route to Hunter.
- "Offer to create CRM contacts for the verified new ones; create them only after the owner says yes." → "Offer to create CRM contacts for the verified new ones; create them with EditCrmRecord only after the owner says yes." — Names Atlas's CRM write tool.

## Renamed

- "rep" → "user", in 2 places — Atlas's word for the person it works for (AGENTS.md, Terminology).

## Frontmatter

- `name` is contact-ranking, Atlas's name for the template's 'contact-ranking'.
- `description` is the template's own description of the skill.

## Description

- `description` rewritten in Grok Bot's built-in pattern (the moment, what it comes before, the neighbouring skill by name): the template's line said what it does, not when; it now says it ranks a batch, hands first touches to cold-outreach (first-touch-drafts folded in there) and leaves one account to stakeholder-map, the developer's decision (2026-11-04, .scratch/verification-2026-11-03/phase-d/decisions.md; issue 64).
