# What changed from the captured text

The text is the 'pist-experiment-designer' skill of Grok Bot's marketplace template product-idea-stress-test, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: pist-experiment-designer description: >- Use this when Product Idea Stress Test has already named a Bottleneck Belief or equivalent primary uncertainty and has selected this skill because an experiment would help. The uncertainty is an input from methodology. Do not invent or replace it. Do not use for empty chat, unresolved clarifying questions, or to issue capital allocation or the overall verdict. ---" — The captured text carries the template's own frontmatter; the package's SKILL.md has Atlas's, built from the name and description.

## Replaced

- "# PIST Experiment Designer" → "# Product Idea Experiment Designer" — PIST is the template's bot's name; the heading names the skill.

## Added

- "Methodology, below, means the product idea stress test this skill serves: the overall analysis of the idea in this conversation." — Methodology was the template's own operating system (its methodology.md and the bot's memory), which doesn't come with the skill; in Atlas the stress test is the analysis of the idea in the conversation, so the word now names that.

## Frontmatter

- `name` is product-idea-experiment-designer, Atlas's name for the template's 'pist-experiment-designer': the template's name is prefixed with its bot's initials (PIST, Product Idea Stress Test); the Atlas name says what it does.
- `description` was rewritten: the template's said Product Idea Stress Test, the template's bot, had already selected the skill; Atlas has no such bot, and Skill finds a skill by its description, so it says what the skill does and when.
