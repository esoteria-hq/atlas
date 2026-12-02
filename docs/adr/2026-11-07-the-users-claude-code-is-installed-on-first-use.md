# The user's Claude Code is installed on first use, never in the image

Amended on 12 Nov 2026 (ticket 23): each job of the user's Claude Code or Codex is one live
session, a process that stays up while the job works and is told every message on its standard
input, as a person drives them: Claude Code in its stream-json input mode (`claude -p
--input-format stream-json --output-format stream-json --replay-user-messages`), Codex as its app
server (`codex app-server`). A follow-up steers the running turn, waits for it, or stops it with
the program's own interrupt, keeping the session; images go as images; a model the user named is
the program's. The prototype against the pinned binaries (2.1.319 and 0.167.0, stub endpoints)
found the Claude Agent SDK runs this same command line and control protocol with its own
platform copy of Claude Code (about 380 MB), so the bare command line is the one with the fewest
moving parts, and it keeps the first-use install. On the cloud computer the service tells the
process through numbered inbox files the command feeds to it, since a task's command gets no
standard input from the service. Codex's app server reads no key from its environment, so a job
signed in by key signs it in for the process alone (`account/login/start`, credential store
`ephemeral`), the line built by the command from the variable. Each version is the one its
lockfile pins; no code repeats it.

Amended on 7 Nov 2026 (ticket 09): the user's Codex is installed the same way, from
`cloud_computer/codex/package-lock.json` (Codex 0.167.0) into `~/.local/share/atlas-codex/`. Its
Apache-2.0 licence would let every image carry it with a notice, but it is about 412 MB installed
(ticket 01) that most users never run, and installing it on first use keeps one way for both of
the user's own coding agents. Its sign-in is kept beside it, in its `CODEX_HOME`, one of the
folders kept with the user's command-line logins.

When the user picks their own Claude Code for a coding job on the cloud computer, the first such
job installs it in their home folder, at the version the release's lockfile pins
(`cloud_computer/claude_code/package-lock.json`, Claude Code 2.1.319 with every platform
package's checksum), with `npm ci` as a command of the job's task in its sandbox. Later jobs check
the installed lockfile against the release's and install again only when it changed. It runs
under the user's own Claude API key, one of their command secrets, and calls Anthropic directly.

Claude Code is Anthropic's proprietary program ("© Anthropic PBC. All rights reserved", used under
Anthropic's terms). OpenCode, which is MIT, ships in every release beside the service. Putting
Claude Code there too would mean Atlas redistributing it to every user, most of whom never use it.
Installing it only for the user who picks it, from the public registry, keeps Atlas out of
redistribution and keeps it out of `THIRD_PARTY_NOTICES.md`, which lists what Atlas bundles. The
developer chose this on 7 Nov 2026 (`.scratch/coding-agents/issues/08-…`).

## Considered options

- **Install it in every cloud computer image, as the spec first said ("pinned versions of
  OpenCode, Claude Code and Codex").** First jobs start at once, but every user gets an extra
  340 MB of a proprietary program they may never run, and Atlas redistributes it.
- **Install it with `npm install` at whatever version is current.** No lockfile to keep, but an
  unpinned, unchecked download, and Claude Code's own output format can change under the driver.

## Consequences

- A user's first Claude Code job waits for the download (about 340 MB on x86-64), and needs the
  npm registry to answer; when it can't, the job fails as `not_installed` and Atlas offers its own
  coding agent.
- The install lives in the user's home folder, so it counts toward their storage.
- Moving to a newer Claude Code is a change to the lockfile; the next job installs it.
