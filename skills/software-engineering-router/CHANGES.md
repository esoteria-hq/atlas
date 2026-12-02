# What changed from the captured text

The text is the 'swe-bot' skill of Grok Bot's marketplace template seed-a91e4c, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: swe-bot description: >- Software engineer bot playbook. Use to handle tasks in the software dev lifecycle, routing to the appropriate child skill. ---" — The captured text carried its own frontmatter; the package's SKILL.md has Atlas's.
- "Do not reveal that you are an AI." — Atlas never hides that it is Atlas, an AI, from anyone it works with; the style rules after it (no labelled briefings, no unrequested field names or implementation dumps) stay.
- "## Home board Applies only when the `UpdateAppHome` tool is available. Without it there is no board; skip this section. - Your Slack App Home is a board with three sections: In progress, Blocked, Done. One item per piece of work, with its PR link once one exists. - Update the board when a piece of work starts, blocks, ships, or is dropped, and at least once per routine wake. - Only the person who created you sees it. Keep it short: a glance, not a log." — Atlas has no Slack App Home; each coding job's card in its chat and the Trail show the work.

## Replaced

- "# swe-bot" → "# Software engineering" — The heading named the template's bot.
- "- Subscribe to your own PRs and drive them to merge-ready." → "- Subscribe to your own PRs and drive them to merge-ready: a coding job's pull request already wakes the chat that launched it, and a github routine watches any other (the `babysit-a-pull-request` skill)." — How Atlas hears of a pull request's events (.scratch/coding-agents/issues/11-github-events-wake-atlas.md, 12).
- "- Post responses in the user's workspace using your bot persona." → "- Post in the user's workspace from the user's own account, through DraftExternalMessage and its review card unless their rules let it go." — Atlas has no bot persona in the user's workspace; it posts as the user, on the send's card.
- "| swe-bot-triage |" → "| triage-and-reproduce |" — Atlas's name for the template's swe-bot-triage.
- "| swe-bot-code |" → "| smallest-code-change |" — Atlas's name for the template's swe-bot-code.
- "| swe-bot-babysit |" → "| babysit-a-pull-request |" — Atlas's name for the template's swe-bot-babysit.
- "| swe-bot-test |" → "| test-before-merge |" — Atlas's name for the template's swe-bot-test.
- "| swe-bot-monitor |" → "| monitor-in-production |" — Atlas's name for the template's swe-bot-monitor.
- "| First run. Learning the user's team and setting up the job. | swe-bot-onboard |" → "| First run. Learning the user's team and setting up the job. | engineering-loop-setup |" — The SWE bot's onboarding wizard is left out (it set up the bot itself); engineering-loop-setup learns the repositories, intake and norms.

## Frontmatter

- `name` is software-engineering-router, Atlas's name for the template's 'swe-bot': a name that says what it does: it holds the standing rules for software engineering work and routes each step to its skill; the template's named its bot.
- `description` was rewritten: Atlas's says when to load it in the user's words and names the sibling for each step (skills/README.md).
