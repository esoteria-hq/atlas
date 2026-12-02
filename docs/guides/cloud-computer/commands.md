# Commands

Managed commands and their receipts (`commands.py`, `terminal.py`), the sandbox and what it binds, CLI logins, the user's secrets in a command, and `/terminal/status`. Moved from `cloud_computer/AGENTS.md`.

- `commands.py` persists command identity/status independently of HTTP connections. A managed
  command started with a `watch` (plain text in any case, `|` between alternatives; never a
  pattern) saves the first complete output line holding it in its receipt (`watched`), reading
  each line once and only its first `WATCH_LINE_LONGEST` characters, so the engine tells the run
  from the receipt alone. Running
  receipts expose output as it arrives, bounded to the same first 1 MB as completed commands;
  stopping retains the captured output. An unknown outcome after restart or executor failure
  keeps bounded partial output together with an explicit uncertainty explanation. Commands are never recreated after an unknown executor outcome. `terminal.py` kills process groups on Stop/timeout; ordinary commands have a restricted sandbox/environment (`terminal_sandbox.py`: the clean environment and the bubblewrap command line). A command whose request names its task folder sees the whole home folder writable at its own path (`/data/home`), `HOME` the home folder, and starts in its task folder; one naming none sees its old `/work` and `/downloads`. `/tmp` is a fresh tmpfs. No command sees the saved sign-ins or the password managers' state: they are the service's user's alone and never bound into a sandbox (`docs/adr/2026-11-15-commands-never-read-the-saved-sign-ins.md`). Supported native document/spreadsheet/files/editor apps alone get their task's X authority by descriptor. A native app (`/computer/open`) whose request names its task folder opens in the same home-folder sandbox, starting in the task folder (the editor's default `untitled.txt` and Files there), its `path` resolved as the file routes resolve it and refused outside the home folder, and LibreOffice's profile kept in the task's own `tasks/<digest>/apps`, bound at `/run/apps`; one naming none keeps `/work`.
  The installed default python3 includes distro NumPy/pandas/Matplotlib/Pillow; task-local
  packages and venvs remain available without changing the shared read-only libraries.
  Read-only `/etc/alternatives` and `/etc/matplotlibrc` resolve distro library/config links,
  and read-only `/etc/libreoffice` and `/etc/fonts` let headless LibreOffice convert files (the
  PDF copy of an Office file Atlas publishes); other host configuration stays behind its existing
  explicit mounts (the task Python analysis-libraries ADR,
  `docs/adr/2026-10-21-terminal-commands-run-headless-libreoffice.md`).
  Ordinary browser-turn release keeps native windows open for viewing and idle hibernation.
  Explicit Stop/timeout and private Take over/Hand back retain their app termination paths.

- `cli_logins.py` owns the user's CLI logins: one folder, `cli-logins/` on the data disk (the
  terminal's user alone, 0700), bound read-write at `/cli-logins` into the sandbox of every
  command whose request names its task folder, of one naming none that asks for it
  (`cli_logins`, from an engine on an older release), and of the native Terminal, which only a person
  types in; `gh`, `glab` and `npm` are sent to their places by the variables they read, and any
  other CLI keeps its sign-in in the home folder's `.config`, `.local` or one of the dot-folders
  Grok Bot keeps (`HOME_FOLDERS`: `.ssh`, `.aws`, `.docker`, `.kube`, …), which are folders in
  `cli-logins/home/` bound by descriptor over the home folder in a home-folder command's sandbox
  (`home_folders`; the home folder keeps only the empty folder bound over). `prepare_home` makes
  them, and first moves into them, once, a sign-in folder or `.gitconfig` the home folder held for
  real from before, where the logins hold none or only an empty one, so binding them hides
  nothing; with `XDG_CONFIG_HOME`,
  `XDG_DATA_HOME`, `XDG_STATE_HOME` and `GIT_CONFIG_GLOBAL` pointed there and git's credentials
  file made beside its config so `git credential-store` saves there too. Folders only: a file
  bound alone breaks a CLI that saves by renaming a new file over it. The one file Grok Bot keeps,
  `~/.netrc`, is instead a link from the home folder to `cli-logins/home/.netrc` (0600), remade
  before each home-folder command (`link_netrc`); a `.netrc` of the terminal's own found in its
  place (a CLI renamed its file over the link) is taken back into the logins first. The folder is bound only while it is a real folder of the
  terminal's user open to it alone (the browser's user owns `/data` and could swap one in), and
  the folder checked is the one bound: it is opened without following a link, checked by its
  descriptor, and bound by that descriptor (bwrap's `--bind-fd`, which closes it). Since
  gh, glab and npm keep their settings beside their logins, the programs a setting of theirs could
  name (pager, browser, editor, npm's script shell, git and Node options) are fixed by the
  variables they read first (`FIXED_PROGRAMS`); for any other CLI Auto Review is the guard. A command that doesn't ask
  gets neither the folder nor the variables. A coding job's commands (its coding agent's turns or
  server, its git steps and Codex's device sign-in, run with `coding_job`) get neither either, nor
  the login stores: each of `HOME_FOLDERS` is an empty, throwaway folder for them, with only the
  coding agents' own folders bound in (`CODING_JOB_FOLDERS`: OpenCode's sessions, Claude Code's
  and Codex's installs, settings and Codex's sign-in), `.netrc` leading nowhere and
  `GIT_CONFIG_GLOBAL` at `/dev/null` (`terminal_sandbox.seen_logins`), so a gh login or git
  credential the user keeps never lets a coding agent push past the server's push rules
  (`docs/adr/2026-11-07-a-coding-jobs-pushes-go-through-the-server-and-its-pull-request-needs-no-card.md`);
  and the user's own coding agent gets only its own secrets (`Program.secrets`). A login one task makes serves every later task, across sleep, restarts and image
  updates. A repository transfer never sees it, Chrome's user can't read it, and commands still
  can't read the saved sign-ins
  (`docs/adr/2026-10-29-the-cloud-computer-may-hold-the-users-command-line-logins.md`).

- `command_secrets.py` owns the user's secrets as a command's request carries them from the
  engine (`secrets` on `/terminal/run` and `/terminal/start`): each set in that command's
  environment with `ATLAS_SECRET_NAMES` naming them, never in a repository transfer's, checked
  again by the runner (names no variable can have, the runtime's own names, 100 secrets, at least
  8 characters and at most 32 KiB each with no NUL, 96 KiB together). The machine keeps none: a
  background command's fingerprint leaves them out, and its receipt (saved 0600) holds its output
  with each value replaced by `[REDACTED]` (`docs/adr/2026-11-02-the-cloud-computers-commands-get-the-users-secrets.md`).

- `/terminal/status` is a retained-artifact read: no claim or execution renewal, with task/epoch/deletion and sleep fences intact, including after release or Stop. See `docs/adr/2026-10-20-retained-command-receipts-do-not-require-execution.md`.
