# What changed from the captured text

The text is the 'pist-evidence-investigator' skill of Grok Bot's marketplace template product-idea-stress-test, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: pist-evidence-investigator description: >- Use this when Product Idea Stress Test has already selected this skill because external evidence would materially improve a named claim, hypothesis, competitor or substitute analysis, prior-attempt search, pricing analysis, or disconfirmation. Do not use merely because a product idea was provided. Do not use for the opening line, empty chat, unresolved founder branches, Method or Preference material, or to issue the overall verdict. ---" — The captured text carries the template's own frontmatter; the package's SKILL.md has Atlas's, built from the name and description.

## Replaced

- "# PIST Evidence Investigator" → "# Product Idea Evidence Investigator" — PIST is the template's bot's name; the heading names the skill.
- "methodology.md owns those. Methodology decides whether this skill runs." → "Methodology, below, means the product idea stress test this skill serves: the overall analysis of the idea in this conversation, which owns those and decides whether this skill runs." — Methodology was the template's own operating system (its methodology.md and the bot's memory), which doesn't come with the skill; in Atlas the stress test is the analysis of the idea in the conversation, so the word now names that.
- "Do not run last30days, deep-research, or a named framework stack unless methodology asked and Quick is not in play." → "Do not run a wide research sweep or a named framework stack unless methodology asked and Quick is not in play." — last30days and deep-research are skills of Grok's that Atlas doesn't have; the rule is the same for a wide sweep in Atlas.
- "10. Tool fallback: use ordinary web search or page fetch." → "10. Tool fallback: use ordinary web search or page fetch (WebSearch, WebFetch)." — Names Atlas's web search and page fetch tools.

## Frontmatter

- `name` is product-idea-evidence-investigator, Atlas's name for the template's 'pist-evidence-investigator': the template's name is prefixed with its bot's initials (PIST, Product Idea Stress Test); the Atlas name says what it does.
- `description` was rewritten: the template's said Product Idea Stress Test, the template's bot, had already selected the skill; Atlas has no such bot, and Skill finds a skill by its description, so it says what the skill does and when.
