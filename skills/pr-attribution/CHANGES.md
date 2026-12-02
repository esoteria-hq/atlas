# What changed from the captured text

The text is the 'engineering-lead-pr-attribution' skill of Grok Bot's marketplace template engineering-lead, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: engineering-lead-pr-attribution description: >- Open and update PRs correctly when working as a bot identity, including co-author trailers for the requesting human. ---" — The captured text carried its own frontmatter; the package's SKILL.md has Atlas's.

## Replaced

- "Use whenever you, or an agent you launched, opens or pushes to a PR on the user's behalf." → "Use whenever a coding job you launched opens or pushes to a PR on the user's behalf." — Atlas's pull requests for code come from coding jobs (the code-changes skill).
- "- If PRs open under a bot identity, every commit the bot authors for a human's request carries a trailer on its own line at the end of the message: Co-authored-by: <Human Name> <human-commit-email>." → "- A coding job's commits carry the user's GitHub name and no-reply address. When the work was asked for by someone else (a teammate's request the user passes on), every commit carries a trailer on its own line at the end of the message: Co-authored-by: <Human Name> <human-commit-email>." — Atlas has no bot identity on GitHub: a coding job commits as the user (atlas/tools/coding_repositories.py), so the trailer credits the person who asked.
- "Use the name and email saved during onboarding." → "Use the name and email saved in memory (the `engineering-loop-setup` skill)." — The template's onboarding is Atlas's engineering-loop-setup.
- "- Open as a draft unless the user's norms say otherwise;" → "- Open as a draft (CodingAgent launch with draft: true) unless the user's norms say otherwise;" — CodingAgent's draft opens the job's pull request as a draft.
- "- Tell launched agents these rules in their brief" → "- Tell launched coding jobs these rules in their brief" — Atlas launches coding jobs.

## Added

- "The job's pull request body is its report, so say this in its brief." — Atlas's server opens a coding job's pull request from the job's title and summary.

## Frontmatter

- `name` is pr-attribution, Atlas's name for the template's 'engineering-lead-pr-attribution': a name that says what it does: the template's name carried its bot's.
- `description` was rewritten: the template's described a bot identity Atlas doesn't have; Atlas's says when to load it in the user's words (skills/README.md).
