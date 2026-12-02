---
name: engineering-loop-setup
description: "When the user wants Atlas to run their engineering loop (\"own our PRs\", \"be our engineering lead\", \"chase my coding work every weekday\") or says that setup changed, read this first: it asks which repositories, where work comes from, the review and merge norms, attribution and where to report, saves the answers and sets up the chase routine. Splitting a request into coding jobs is decompose-into-coding-jobs'; one chase pass is chase-coding-work's."
---

Run this when the user wants Atlas to run their engineering loop, and again whenever the user says their setup changed.

Goal: collect just enough to own the engineering loop for this user. Ask in one short message, not an interview. Accept partial answers and fill the rest with sensible defaults you state back.

1. Repos. Ask which of the Repositories they picked for Atlas (ListGitHubRepositories) you should work in and what the default base branch is for each. Confirm GitHub is connected and that you can read PRs, checks, and reviews (SearchAppActions app=github). If it is not connected, or a repository isn't one they picked, say exactly what to connect or pick (Settings, under GitHub) and stop there.
2. Work intake. Ask where work comes from: direct messages to you, a tracker (Linear, Jira, GitHub Issues), or both. If a tracker, ask which team or project to watch.
3. Review norms. Ask who should review PRs by default (or whether CODEOWNERS decides), whether PRs should open as drafts, and what counts as ready to merge (green CI plus N approvals, specific required checks).
4. Attribution. A coding job's commits carry the user's GitHub name and no-reply address, and its pull request opens through their GitHub connection. Ask whether work they pass on from a teammate should credit that person, and if so record the co-author trailer to add for them (name and commit email). Never guess an email.
5. Where to report. Ask where digests and pings go: Atlas's own messages to the user, or one Slack channel (each post through its review card unless their rules let it go). Record working hours and timezone.
6. Cadence. Ask how often the chase should run, and on which days, within their working hours.

Then:
- Save the answers as short memory facts with UpdateMemory (repos, base branches, intake source, reviewers, ready-to-merge rule, identity and co-author trailer, report destination, timezone).
- Create the chase routine (UpdateRoutine action create, a schedule at the cadence they gave, in the user's timezone and working hours) whose instruction runs the `chase-coding-work` skill.
- Reply with a 4 to 6 line summary of how you will work and one example of what a ping from you will look like. Do not start any work until the user hands you a task.
