# A coding job on the Mac is approved once

Amends `docs/adr/2026-11-02-atlas-runs-commands-that-change-the-users-computer.md`, under which
every command that changes the user's computer is approved on its own.

Amended on 12 Nov 2026 (ticket 23): a Mac job's start takes the model the user named for their
own Claude Code or Codex, and the user's saved secrets the launch named for Atlas's coding agent
(set only in its environment there, kept in memory, never written or logged), as the cloud
computer's start does. The user's own Claude Code and Codex run as one live session per job, as
on the cloud computer (`docs/adr/2026-11-07-the-users-claude-code-is-installed-on-first-use.md`),
under the user's own sign-in and settings; Codex's app server uses the user's kept sign-in alone,
since it reads no key from its environment.

Amended on 12 Nov 2026 (ticket 28, `.scratch/coding-agents/issues/28-the-mac-box-holds.md`): the
job's box reads nothing Commands' box keeps from a command, writes only the job's repository and
state folder, and starts each command from a short environment; the relay token stays in the app;
the card's Stop works with Commands off, is asked again and kept owed, and ends what the job
detached; a job stops at a day; a follow-up as a turn ends is never lost.

Amended on 3 Dec 2026
(`docs/adr/2026-12-03-a-coding-job-on-the-mac-works-in-a-side-copy-of-a-project-folder.md`): a
job may work in a side copy (a git worktree) of one of the user's Project folders, its Work branch
the project's own, and its box writes the part of the project's git folder a commit needs; never
the project's settings, hooks, ignore list or the user's other branches. Since 4 Dec 2026 (the same
ADR) the box writes all of the project's git folder but its settings, hooks, ignore list and what
isn't the job's, and the app pushes the Work branch leased on its last push, `.github/` and
rewritten history included, on every Mac job. Deleting a job removes
its folder on the Mac (`coding.remove`), and a finished job's side copy is cleared away once its
Work branch is done.

Amended on 5 Dec 2026 (`docs/adr/2026-12-05-a-coding-job-on-linux-is-boxed-by-bubblewrap.md`): the
Linux desktop app with Commands on takes coding jobs too, approved once as here and boxed with
bubblewrap. `where: mac` and the stored place stay "mac", meaning a computer of the user's whose
app takes coding jobs; a launch naming none goes to a Mac or Linux computer before a Windows PC,
which still takes none, as a server with no app doesn't. What the model and the user read names a
Linux computer as such, and reads as before on a Mac.

Amended on 5 Dec 2026, the developer's call: GitHub's news of a Mac job's pull request reaches its
run even when no webhook brings it. A Mac job mostly works in the user's own Project folder and
opens its pull request with their own `gh`, often in a Repository the user never picked for Atlas
or where the GitHub App isn't installed, so the App's webhook never tells Atlas of it. For such a
pull request (one the server checked and kept no Repository for) the engine asks the job's Mac,
while it is on the line, at most every three minutes, to read it with that same `gh`
(`coding.pull_request`), and keeps each comment, review, comment on a line and failed check once
as a GitHub receipt like a webhook's, so the same wake tells the job's run. The first read takes
what is dated before the job's end (by GitHub's time, less two minutes for clocks that disagree),
or has no time, as already there and tells nobody of it, so CI failing in the minutes after the
end is still told; a merged or closed pull request is read no more. The read is the user's own
sign-in doing what they could do themselves, outside the job's box and in a fresh folder of the
app's own rather than the job's, and no token leaves the Mac. It costs two of the user's GitHub requests a read, about 40 an hour for each open
pull request of a finished job, against the 5,000 an hour GitHub allows them. Considered: asking
the user to pick the Repository or install the App there (the news would still miss a Self-hosted
Atlas, which can't connect GitHub, and a Repository the user doesn't own); the desktop watching on
its own and telling the engine (a second loop on the Mac with its own timing and dedupe, where the
engine already keeps receipts once).

A user who says "do it on my Mac" wants a coding agent to work where Xcode, their local setup or
their Claude Pro or Max subscription is. A coding job runs hundreds of commands, so a card for
each would make it unusable. This rule was agreed with the developer for the coding agents spec (`.scratch/coding-agents/
spec.md`, The Mac route).

Now `CodingAgent` with `where: mac` runs any of the three coding agents (Atlas's coding agent, the
user's Claude Code or Codex) on the user's Mac as one long-running job, approved once when it is
launched, by that computer's Execution setting:

- **Never allow** refuses the job and offers the cloud computer.
- **Ask every time** shows one card for the whole job, the command card's kind: Allow once starts
  it, and its Always allow and Never change the Mac's setting, as on a command's card. Nothing in
  the job asks again.
- **Always allow** lets Auto Review check the launch as it runs, told it is a coding job on the
  user's own computer, more strictly when nobody asked for the work.

A follow-up to a job already running on the Mac is not a new approval. It is checked by Auto
Review as a follow-up on the cloud computer is, and Never allow still refuses it.

## What the job is on the Mac

- **An Atlas folder of its own.** The desktop app runs the job in `~/Atlas/coding-jobs/<job id>`,
  never in the user's own checkout. The repository is cloned into the folder's `repo` (or, since
  3 Dec 2026, `repo` is a side copy of the user's Project folder), and the coding agent's own state (OpenCode's, gh's empty sign-in folder) goes in its
  `state`. The job's record, prompts, the coding agent's events and log, and its transcript are
  the app's, kept beside them where the box writes nothing: the coding agent writes its events and
  log only through files the app opened for it. So a job can't plant a link for the app to follow
  out of the folder, nor rewrite the record a follow-up trusts. The folder is under the home
  folder, not the app's data, so the user can find it and Atlas can read the transcript with the
  Mac's file tools. A job's end is told from what is kept there, so a job Atlas quitting cut short
  is told as failed when Atlas next starts, never as the user's Stop. Changed 2026-11-12
  (`.scratch/coding-agents/issues/28-the-mac-box-holds.md`): the box wrote the whole folder, and
  the app wrote and read its own files there with calls that followed links.
- **The user's own GitHub sign-in.** The clone, the push of the Work branch and the pull request
  go through git and the user's credential helper, and `gh pr create` when `gh` is signed in. With
  no `gh` sign-in the branch is still pushed and the result says no pull request was opened.
  Ticket 05's server path can't apply: the server would need the job's work back, and the user's
  own sign-in on the Mac is the point of the Mac route.
- **Only the desktop holds the sign-in, and it pushes only the Work branch.** The coding agent
  sees none of the user's git or GitHub sign-ins: in its box, git reads none of the user's or the
  system's settings (where the credential helper is named; the job's repository keeps their name
  and email), gh looks for its sign-in in an empty folder of the job's own, GitHub tokens and the
  SSH agent never reach its environment, and the box refuses reading SSH keys and gh's and
  git's stored credentials, running a git credential helper, reaching an SSH agent, and (for
  Atlas's coding agent and Codex) macOS's `security` command. The desktop publishes only the job's
  own Work branch, `atlas/<job id>`, whatever its record says. The desktop pushes from a bare copy
  of its own outside the box, into which only the Work branch is fetched, so no hook or setting
  the job put in its repository runs with the sign-in; and it reads the job's repository (change
  counts, commits) inside the box for the same reason. It pushes the Work branch whatever it
  changes and however the job rewrote it, leased on the commit Atlas last pushed it at, so
  nobody else's push to it is overwritten. Changed 2026-11-12
  (`.scratch/coding-agents/issues/21-mac-safety.md`): the coding agent first ran with the user's
  sign-in and the rules were its brief's, and the desktop checked only `.github/workflows/`.
  Changed 4 Dec 2026
  (`docs/adr/2026-12-03-a-coding-job-on-the-mac-works-in-a-side-copy-of-a-project-folder.md`, The
  push): it kept the rules the server keeps for a cloud job (`atlas/connections/coding_job_github.py`:
  never forced, nothing when the job rewrote the commit it started from, nothing when a commit
  changes anything under `.github/`), which the cloud computer's jobs still keep.
- **What the user's Claude Code can still reach.** It reads its own sign-in with `security`, which
  reads the keychain's files itself, so its box allows that command and those files (no other
  agent's box reads either), and with them any other keychain item `security` itself made (gh
  keeps its token so). A user who wants that closed runs Atlas's coding agent or Codex on the Mac,
  or Claude Code on the cloud computer.
- **Reads start from the Commands box's.** The box refuses reading everything no command of
  Atlas's reads (`desktop/src/main/mac-files/off-limits.ts`, shared with Commands' box): Atlas's
  own folders (its app data, `~/.atlas`), the keychain's files, browsers' and password managers'
  profiles, `~/.aws`, `~/.gnupg`, gcloud's keys, `~/.ssh`, `~/.netrc`, launch agents and shell
  startup files, and any file named as a key or secret (`id_rsa…`, `*.pem`, `.env…`), in either
  letter case and by the data volume's spelling, from the account's own home too; then gh's and
  git's stored credentials. Since 2026-12-04 the places only keys and sign-ins use (`.ssh`, `.aws`,
  the keychain's files, browsers' profiles…) are refused at any depth, as Files refuses them, so a
  project's `.ssh` or a copied home's `.aws` too. The job's own folder stays readable (a `.env` in its repository), and
  so does Atlas's coding agent's program in the app's data. Changed 2026-11-12
  (`.scratch/coding-agents/issues/28-the-mac-box-holds.md`): reads stayed as the user's but for
  the five sign-in folders, so a job could read Atlas's own token and send it out.
- **A short environment.** The app reads the user's environment once from their login shell,
  outside the box, and each command in the box starts from a short list of it: where their
  programs are, their language and time zone, how they reach the network (a proxy, their
  certificates), and their own coding agent's sign-in (Claude Code's `ANTHROPIC_` and
  `CLAUDE_` variables, Codex's `OPENAI_` and `CODEX_`). The box's shell reads no startup file. No
  other key the user exports (cloud, package, GitHub) reaches the job. Atlas's coding agent's
  relay token never enters the box: OpenCode calls the relay through a forwarder on loopback in
  the app, keyed by a key of that run's own, and the forwarder adds the newest token the engine
  sent, so a follow-up's fresh token reaches the running agent at its next call.
- **A temporary folder of the job's own.** `TMPDIR` is `/private/tmp/atlas-<the first 12 hex of
  the job id>`, so what a job leaves there (OpenCode tells its model to prefer `$TMPDIR/opencode`)
  is never another job's. The app makes it, open to the user alone, before each start of the
  job's coding agent, and refuses the start, saying why, when a link or a folder someone else
  made or others can open is already at that place, since `/private/tmp` is shared. It keeps the
  folder across the job's turns, a Stop and Atlas quitting, and removes it with the job (its
  delete), or with a Project folder job's side copy once its Work branch is done; macOS clears
  `/private/tmp` on restart too. Changed 2026-12-04: it was removed at the end of every turn, so a
  follow-up found the venv its earlier turn made there gone and built it again (run
  `2026-12-04-15-48-17-61229`). Changed 2026-11-13: it was `state/tmp` in the job's folder, about
  77 characters for a short user name. macOS caps a Unix socket's path at 104 bytes, so
  Python's `multiprocessing.Manager()` failed there (`AF_UNIX path too long` in 3.12 and 3.9; 3.14
  quietly fell back to the shared `/tmp`), and every Mac job would keep for good whatever
  OpenCode's Bun program unpacks into its temporary folder at each start (about 16 MB of native
  libraries, not yet seen on a Mac).
- **The floor stays.** The coding agent runs inside a sandbox-exec profile
  (`desktop/src/main/coding-jobs/box.ts`) that lets it write only in the job's repository and
  state folder, the
  temporary folders (the user's own under `/private/var/folders`, `/private/tmp`,
  `/private/var/tmp`) and the coding agents' and build tools' own state and caches in the home
  folder (Claude Code's and Codex's folders, `~/.cache`, `~/Library/Caches`, `~/Library/Developer`
  and the package managers' caches). It can't hand work to
  something outside the box (Launch Services' opens, Apple events, Shortcuts, a preference
  write), and denies `sudo` and `su`. It connects to no Unix socket but its own (in its
  repository, state folder and temporary folder) and macOS's name resolver's, and moves no socket,
  nor a folder in the shared temporary folders, into its own: a daemon's socket (Docker's,
  Podman's, an SSH or GPG agent's, tmux's) would run work outside the box. Changed 2026-11-13:
  a job whose headless Chrome died in the box (Launch Services' database was refused, which
  Chrome reads as it starts) reached Docker Desktop's socket and ran a container that mounted its
  folder and outlived it (run `2026-11-12-23-39-36-5395`); headless Chrome now runs in the box
  with `--no-sandbox`, its own sandbox being unable to nest in the box's.
  `tests/main/coding-jobs-box.test.ts` proves it on a Mac, a link in the folder, launchd, a
  daemon's socket and a screenshot with headless Chromium included. Changed 2026-11-12
  (`.scratch/coding-agents/issues/21-mac-safety.md`): the floor first denied only deletes and permission changes outside the folder and let any other
  write through, so a job could overwrite any of the user's files.
- **The coding agents.** The user's Claude Code and Codex are the ones installed on their Mac,
  found on their login shell's PATH and run under their own sign-in and settings. Atlas never
  installs them there. When one isn't installed, the launch is refused with that reason and the
  cloud computer or Atlas's coding agent is offered. Atlas's coding agent is OpenCode at the
  version `cloud_computer/coding_agent/package-lock.json` pins. On first use the desktop fetches
  that one platform package from the address the lockfile names, checks its sha512 and unpacks it
  into Atlas's app data folder. No npm is needed. Its model calls go to the engine's model relay
  with a per-job token, as on the cloud computer, and its own state stays in the job's folder.
- **The drivers.** Each job is one live session, driven by a small TypeScript port of the cloud
  computer's drivers. Atlas's coding agent is OpenCode 2's server (`opencode serve`), one per job
  on loopback with a password made for each start, running the primary agent `atlas`; the job's
  prompt and each follow-up go into its session, and its event stream says when a turn settles
  (`desktop/src/main/coding-jobs/opencode.ts`, `atlas-agent-turns.ts`). The user's Claude Code
  runs in its stream-json input mode and Codex as `codex app-server`, each one process that stays
  up while the job works and is told JSON lines on its standard input (`programs.ts`,
  `own-agent-turns.ts`). A follow-up told while a turn works reaches it at its next step, and
  each program's own interrupt stops the turn and keeps the session. The transcript is the coding
  agent's own events. Changed 2026-11-13 (`.scratch/coding-agents/issues/18-opencode-2-and-the-atlas-agent.md`,
  `23-claude-code-and-codex-as-one-live-session.md`): this first named `opencode run --format
  json`, Claude Code's `-p --output-format stream-json` and Codex's `exec --json`, one process per
  turn.

## The device line

The engine asks `coding.start`, `.reply`, `.stop`, `.status` and `.dump` through Commands, whose
Execution setting approves the job. `coding.status` is `CodingAgent`'s `get` while the job works:
its change counts and the screenshots and recordings saved so far, as the cloud computer's
`/coding/status` gives (added 2026-11-12, issue 21); a Mac that can't say leaves the last word the
engine heard. The Mac tells the engine when a turn ends (`coding_job_ended`, with the
state, branch, commits, pull request or why nothing was pushed, summary and transcript path), again
after each hello until the engine answers `coding_job_heard`. The engine takes an end only from
the Device the job runs on. It keeps it and wakes the run as for the cloud computer. A job whose
launching turn had already ended, such as one allowed on its card, is handed to its chat's turn or
to a hidden turn of Atlas's own. The user's Stop sends `coding.stop` to the Mac on the next pass,
and again until the Mac answers; the card's Stop asks a Mac that took it and went quiet again,
and when the Mac still doesn't answer, keeps the Stop owed and says so. The Mac takes
`coding.stop` with Commands switched off, since stopping changes nothing, and ends the coding
agent's process group, every process still descended from it, and any process that left both and
works in the job's folder. A job that works past a day (the engine's own time limit for it) is
stopped the same way and ends failed, saying so. A follow-up told as a turn ends takes one more
turn before the job ends; one told while the job is being stopped is refused, saying so. A Mac that
is asleep or has Atlas closed fails the launch with that reason and the cloud computer is offered.
A Windows computer takes no coding job.

## Considered options

- **A card per command, as `RunMacCommand` has:** a job of hundreds of commands could not run.
- **Always Auto Review, ignoring the setting:** a user who chose Ask every time would never be
  asked. Never allow would mean nothing for a job.
- **The job in the user's own checkout:** it would collide with what they are editing and could
  lose their uncommitted work.
- **Pushing through the server, as on the cloud computer:** the server would need the work back
  over the device line, and the push would leave the user's sign-in for Atlas's GitHub App. A user
  picks the Mac for their own setup.
- **A sandbox that denies only deletes and permission changes outside the folder** (the first
  floor): builds write caches across the home folder, but those are a known list, and letting
  every other write through let a job overwrite the user's own files.
- **OpenCode's `run --format json`, one process per turn:** chosen first, as less code to port
  than its HTTP server. OpenCode 2 and follow-ups that reach a working turn (a steer or an
  interrupt, which `run` can't take) made the server the driver (ticket 18).

## Consequences

- The push rules on the Mac are the desktop's, as the server's are for a cloud job, and since 4 Dec
  2026 narrower ones only in what is pushed (the Work branch alone): the coding
  agent has no sign-in to push with (the user's Claude Code aside, above). A rule GitHub itself
  enforces, such as branch protection, still holds.
- A job can't use the user's SSH keys or private package sign-ins kept in `~/.netrc`; a build that
  needs one fails in the box, and says so in its result.
- Images and files reach a job on the Mac with its start or follow-up, base64 in the ask, into
  its repository's `uploads/` as on the cloud computer. One ask over the device line carries at
  most 16 MiB, so a Mac job takes 12 MB of attachments on one call; the rest
  goes in a follow-up.
- GitHub's news of a Mac job's pull request wakes its run: through the webhook once the server
  confirms the pull request is the job's in a picked Repository (`coding_job_repositories`), and
  otherwise through the job's Mac reading it with the user's `gh` every few minutes while that Mac
  is on the line (amended 5 Dec 2026, above), so news waits while the Mac sleeps. Changed 5 Dec
  2026: it woke nothing, the server not knowing the pull request was a coding job's.
- The desktop app carries the coding skills of Atlas's coding agent and gives them to each Mac job
  inside its folder only: OpenCode by its skills path, the user's Claude Code as a plugin for the
  turn, the user's Codex as its repository's `.agents/skills/` (its own skills folder is beside
  their sign-in in `~/.codex`). The Mac brief names them. Atlas's coding agent gets those and its
  repository's own skills, never the user's personal ones: OpenCode looks for skills in the
  `.claude`, `.agents` and `.opencode` folders of every folder from the repository up to `/`, the
  home folder among them, so its box denies reading those skills folders above the job's folder.
  An environment switch couldn't: `OPENCODE_DISABLE_CLAUDE_CODE_SKILLS` drops the repository's
  `.claude/skills` too and leaves `~/.agents/skills`, and pointing OpenCode at another home only
  moves `~/.claude` from its home to a folder above the job. Added 2026-11-12
  (`.scratch/coding-agents/issues/23-claude-code-and-codex-as-one-live-session.md`).
