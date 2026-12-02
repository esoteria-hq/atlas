# What changed from the captured text

The text is the 'engineering-lead-onboard' skill of Grok Bot's marketplace template engineering-lead, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: engineering-lead-onboard description: >- First-run setup: learn which repos, work tracker, review norms, bot identity, and digest channel to use, then turn on the weekday chase routine. ---" — The captured text carried its own frontmatter; the package's SKILL.md has Atlas's.

## Replaced

- "Run this once when the bot is first created, and again whenever the user says their setup changed." → "Run this when the user wants Atlas to run their engineering loop, and again whenever the user says their setup changed." — Atlas has no bot created per job; the skill runs when the user asks for the setup.
- "1. Repos. Ask which repositories you should work in and what the default base branch is for each. Confirm the GitHub (or other forge) plugin is connected and that you can read PRs, checks, and reviews. If it is not connected, say exactly what to connect and stop there." → "1. Repos. Ask which of the Repositories they picked for Atlas (ListGitHubRepositories) you should work in and what the default base branch is for each. Confirm GitHub is connected and that you can read PRs, checks, and reviews (SearchAppActions app=github). If it is not connected, or a repository isn't one they picked, say exactly what to connect or pick (Settings, under GitHub) and stop there." — Atlas reaches GitHub only, through its GitHub connection, and works only in a Repository the user picked (glossary: Repository).
- "4. Bot identity and attribution. Ask whether you open PRs as the user or as a bot identity. If a bot identity, record the co-author trailer to add for the requesting human (name and commit email). Never guess an email." → "4. Attribution. A coding job's commits carry the user's GitHub name and no-reply address, and its pull request opens through their GitHub connection. Ask whether work they pass on from a teammate should credit that person, and if so record the co-author trailer to add for them (name and commit email). Never guess an email." — Atlas has no bot identity of its own on GitHub: a coding job commits as the user (atlas/tools/coding_repositories.py); the `pr-attribution` skill says how a teammate is credited.
- "Ask where digests and pings go: a DM, or one Slack channel." → "Ask where digests and pings go: Atlas's own messages to the user, or one Slack channel (each post through its review card unless their rules let it go)." — Atlas messages the user itself; a Slack post goes from the user's account through DraftExternalMessage's card.
- "- Create the weekday chase routine from the engineering-lead-chase routine with the user's timezone and hours." → "- Create the chase routine (UpdateRoutine action create, a schedule at the cadence they gave, in the user's timezone and working hours) whose instruction runs the `chase-coding-work` skill." — The template's chase routine didn't come with its skills (.scratch/template-skills/spec.md, Unit of import); Atlas saves its own routine for the chase, at the cadence the user gave (step 6).
- "6. Cadence. Default the chase to every 30 minutes on weekdays during working hours. Offer to change it." → "6. Cadence. Ask how often the chase should run, and on which days, within their working hours." — Atlas's instructions carry no fixed default the user didn't give (.scratch/coding-agents/research/final-review.md, item 26): how often to chase is the user's call.

## Added

- "with UpdateMemory" — Names Atlas's memory tool.

## Frontmatter

- `name` is engineering-loop-setup, Atlas's name for the template's 'engineering-lead-onboard': a name that says what it does: it sets up Atlas to run the user's engineering loop; the template's named its bot's first run.
- `description` was rewritten: the template's described its bot's first run; an Atlas Template skill loads when the user asks for the setup, so its description says when, in their words, and which sibling is for what (skills/README.md).
