# What changed from the captured text

The text is the 'Nightly code-quality audit (4am)' routine of Grok Bot's marketplace template nightly-audit-engineer, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "Ask the importing user for: - Timezone - Slack channel id" — Atlas has no template importer: the time is asked above, the timezone is the user's, and the update goes to the user, not a Slack channel.

## Replaced

- "Ask the importer when to run. Default is 4am if they do not pick a time." → "Ask the user when to run. Default is 4am in their timezone if they do not pick a time. Save it as a routine (UpdateRoutine action create, a daily schedule) whose instruction runs this skill." — Atlas has no template importer; the routine is the user's, saved with UpdateRoutine (the writing-routines skill).
- "- Never clone the repo locally — use remote APIs and cloud agents only." → "- Never clone the repo locally — use remote APIs and coding jobs only." — Atlas's coding hand-off is a coding job.
- "- agent done is not task done: stay in progress until the change is merged." → "- a job done is not the task done: a cleanup stays open until its pull request is merged, so each run first reads the pull requests earlier runs recorded (UpdateRoutineProgress notes) and leaves an area with an open cleanup alone." — A routine run ends each night; its notes carry the open cleanups to the next one.
- "launch a few research-only cloud agents that together cover the whole assigned directory, every file." → "launch a few research-only coding jobs (CodingAgent launch) that together cover the whole assigned directory, every file." — Atlas's coding hand-off is a coding job; one that commits nothing opens no pull request.
- "Wait for all research agents to finish." → "Wait for all research jobs to finish: each one's end wakes the run." — A coding job's end wakes the run that launched it.
- "3. {slack_channel_id}: for each remaining area, start one cleanup cloud agent with the aggregated findings," → "3. CLEANUP: for each remaining area, start one cleanup coding job with the aggregated findings," — A template placeholder in the step's label; the steps are labelled by what they do (RESEARCH, AGGREGATE). Atlas's hand-off is a coding job.
- "send the owner a short lowercase update" → "send the user a short lowercase update (SendToUser)" — Atlas's word for the person it works for, and its message tool.
- "Fires on: - cron `0 4 * * *`" → "Fires on: a daily schedule, `0 4 * * *` in the user's timezone unless they picked another time." — The routine's trigger as Atlas saves it.

## Frontmatter

- `name` is nightly-code-audit, Atlas's name for the template's 'Nightly code-quality audit (4am)': a name that says what it does: the template's routine, taken as a skill (.scratch/coding-agents/spec.md, Prompts and skills), named for its job rather than its hour.
- `description` was rewritten: the template's described its routine; Atlas's says when to load the skill in the user's words and which sibling is for what (skills/README.md).
