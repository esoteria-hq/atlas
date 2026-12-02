# Coding agents stay current through a weekly checked update

Atlas's coding agent is stock OpenCode, and the user's Claude Code and Codex run at pinned
versions. Each version is written once, in its folder's lockfile (`cloud_computer/coding_agent/`,
`claude_code/`, `codex/`), and every upstream release reaches Atlas through one update PR a week
that Renovate opens for those three folders alone (`renovate.json`). It waits three days after a
release, since OpenCode often ships a fix within hours, and refreshes each lockfile with the
platform packages' checksums. Before it merges, CI runs the cloud computer's coding job
conformance for all three agents (the `cloud-computer` workflow, on any change under
`cloud_computer/`) and the desktop's coding job tests (`scripts/ci_changes.py` counts
`coding_agent/` as read by the desktop). One real coding job is owed as well, because a recorded
model relay can't see the agent's behaviour drift: CI's `evidence` check fails a PR that moves a
coding agent's lockfile until its description names a `verify-atlas` run id, and no `Nothing to
drive:` reason stands in for it.

An update then reaches users without anything else to do. Cloud computers take it with the next
server release, at their next boot (`take-release.sh` installs the release, and `provision.sh`
runs `npm ci` in `coding_agent/`); the user's Claude Code and Codex install the new version at
their next job, which finds the installed lockfile differs from the release's. Macs take OpenCode
with the next desktop release, since the lockfile is built into the app: the first coding job
after it downloads the new version, and the older download is deleted once the new one is in
place. A job already running keeps the binary it started with.

A nightly run (`.github/workflows/opencode-next.yml`) tries OpenCode's `dev` build against the
coding job conformance and opens an issue when it breaks, so a break is seen before a release
ships it. It blocks nothing, runs only when `dev` moved since its last run, and follows builds,
never single commits.

## Considered options

- **A fork of OpenCode.** Rejected: about 45 releases in 60 days would mean weekly merge conflicts
  and fixes that stop arriving. What Atlas needs (its own `atlas` agent and prompt, skills, the
  relay as its provider, turned-off built-in skills) is configuration; anything config can't do
  goes upstream as a PR, with a plugin as the workaround meanwhile.
- **Dependabot.** It can group the three folders and wait after a release (its `cooldown`) too.
  Renovate was taken because its own validator and a local dry run prove the config before it
  ever runs, which matters while CI can't.
- **Following every commit.** The nightly `dev` run sees breaks early; the update itself takes
  only releases.
