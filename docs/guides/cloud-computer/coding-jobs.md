# Coding jobs

Atlas's coding agent (OpenCode) on the cloud computer: its server, skills, receipts, follow-ups, files and artifacts; and the user's own coding agents, Claude Code and Codex. Moved from `cloud_computer/AGENTS.md`.

- `coding_jobs.py` runs coding jobs (`/coding/start`, `status`, `transcript`, `dump`, `reply`, `cancel`,
  `coding_routes.py`, contracts in `contracts_coding.py`): Atlas's coding agent, OpenCode 2
  (`@opencode/cli`, `opencode.py`, installed from `coding_agent/package-lock.json`, driven
  through version 2's `/api` routes and its `/api/event` stream), served for each job as a
  managed command of the job's task through the terminal's `start_long` (the service's own way past
  the hour a request may ask for, up to a day, `terminal.LONGEST_MANAGED_SECONDS`), in the task's
  sandbox, on a loopback port with a password made for each start. Its one provider is the engine's
  model relay on the Responses wire, reached through the server's gateway, with the job's token as a
  command secret (`CODING_JOB_TOKEN`), so no model key is here
  (`docs/adr/2026-11-07-atlas-s-coding-agent-reaches-the-model-relay-through-the-gateway.md`);
  it runs unattended (no permission asks, no question tool, nothing outside its repository). Its
  sessions run the primary agent `atlas` its configuration defines and makes the default, whose
  system text is "You are Atlas's coding agent." and the job's brief, so OpenCode's own prompt
  ("You are opencode … never commit") never reaches the model. A server of each job's own, in its
  task's sandbox, rather than OpenCode's shared background service, which would serve every task
  from one process outside their sandboxes. Its
  coding skills (`coding_agent/skills/<name>/SKILL.md`, each with a `PROVENANCE.md`: systematic
  debugging, test-driven development, code review, simplifying code, a spike, fixing CI and merge
  conflicts, from Hermes and other MIT-licensed sources) reach every job through the config's
  `skills`, pointed at the installed release (`opencode.SKILLS`), outside the repository so
  no checkout carries them into Atlas's own skills; `tests/test_coding_skills.py` checks them. Its
  server, like the user's own coding agents' processes below, keeps its temporary files beside
  the job's others, `~/coding-jobs/<job id>.tmp` (`TMPDIR`, `coding_files.with_temporary_folder`),
  never the sandbox's `/tmp`: OpenCode tells its model to prefer `$TMPDIR/opencode`, so the paths
  a job prints and shows are its own folder's. A job
  starts at once: the repository is put on its Work branch, the server started, the prompt sent
  in a session of the `atlas` agent, and the server's event stream watched until the turn settles
  (checked on after 30 s with no news); after each step the receipt takes the job's change counts
  (`changes`: lines added and removed and files changed, `git diff --numstat` against the commit
  it started at) and every artifact saved so far.
  The job's receipt (state, branch, the commits there since it started, the coding agent's last
  words, an error, and `work`: once its Work branch moved, a bundle of that branch alone from where
  it started, made by a command of the job's task at `~/coding-jobs/<job id>.work.bundle`, with its
  digest and tip, which the engine reads by `/coding/file` and checks and pushes itself; the machine
  holds no GitHub key and pushes nothing) and its transcript are saved as a command's receipt is (0600, swapped in
  whole, `coding-jobs/` on the data disk), the server then stops, and `/coding/status` reads the
  receipt as `/terminal/status` does, without a live lease; `/coding/cancel` and `/coding/file`
  (the job's bundle and the artifacts its receipt names, nothing else) take no lease at all (the
  job's owner is still checked), since the engine's Stop, and its read of the job's work at its
  end, must reach a job whose task answered, stopped or moved on to a later execution. A follow-up told while it works goes
  as its `mode` says into OpenCode's own inbox: `steer` reaches the running turn at its next step,
  which changes course without starting again, `queue` waits for its current reply, and
  `interrupt` stops the turn and is told next (the user's own coding agents take all three the
  same way in their live sessions, below); one told after the end serves OpenCode again on the same
  session, and a later task of the job's chat naming the job's task (`from_task_id`) takes the
  ended job over, its next turn that task's command; a routine's next run does the same naming
  the earlier run's session too (`from_session_id`), and the job moves to its session. `coding_files.py` holds what a job is handed
  and leaves: `images` and `files` on a start or reply, home folder files checked against
  its limits (25 MB each, a video 15 MB, 46 MB a call, documents or text only, .env-style names
  refused) and copied into the repository's `uploads/` (left out by `.git/info/exclude`), listed
  in the prompt, each image also an OpenCode file part (the relay's model is told it takes
  images); the screenshots and recordings the coding agent saved in the repository's
  `atlas-artifacts/` (left out by `.git/info/exclude` too), every one while it works and those
  named in its last words once it ended (twelve at most), each
  in the receipt's `artifacts` by its home folder path, digest, kind (image or video) and size
  for the engine to read as a saved file, show the user and link in the pull request; and the full
  transcript, JSONL at `~/coding-jobs/<job id>.transcript.jsonl`, written
  at every end (its path in the receipt's `transcript`) and by `/coding/dump`. A restart watches working jobs again; one whose server went meanwhile ends `unknown`,
  and a task's Stop or deletion stops its server like any command (the job ends `stopped`). At
  most two run at once. Each job ends once: one lock per job (`coding_receipts.JobLocks`; a step
  that needs it takes the `Held` lock as an argument) holds a follow-up, a cancel and the
  watch's last look and end apart, so a follow-up told as the turn settles is in the turn the
  watch then sees running or is told after the end, and a cancel that waited on an end answers
  it; a watch that breaks on any error ends the job `failed` (`coding_receipts.UNEXPECTED`), and
  a job ended before its repository was put on its Work branch (`prepared`) shows none of the
  repository's history as its commits or changes. What a job saves (transcripts, last words,
  error, commit subjects) hides the values of its secrets, the relay token and OpenCode's password
  among them (`Receipts.hide`, in memory only), as a command's saved output does. A failure
  says what happened in plain words ("Atlas's coding agent couldn't start on the cloud
  computer."); OpenCode's own words go to the service's log. Tests stand a pretend OpenCode at the far end (`tests/fake_opencode.py`);
  the real one runs in the Docker check (`infra/cloud-computer/conformance/coding_job.py`).

- `own_agent_jobs.py` runs the same coding job with one of the user's own coding agents
  (`own_agents.Program`: Claude Code, `claude_code.py`; Codex, `codex.py`; a start naming `agent:
  claude_code` or `agent: codex`; `coding_agents.py` sends each request to whichever holds the job,
  each with its own records on the data disk, `claude-code/` and `codex/`). Both runners use what
  every coding job shares, `coding_receipts.Receipts` (receipts and transcripts on the data disk,
  the jobs being watched, a start's checks and attachments, the Work branch, commits and work
  bundle), as a part, neither one a kind of the other, and the same held-lock type
  (`coding_receipts.JobLocks`), each with its own set of locks. Each coding agent runs at most
  `MOST_RUNNING` jobs at once: a start past that, or a follow-up starting an ended job again, is
  taken and waits its turn (`waiting`), first come first served, and starts on its own when one
  ends (`Receipts.take_turn`); a cancel while it waits ends it stopped, never started, and a
  restart ends it `unknown`, saying it never started. Each job is one live session: one process of
  the program, a terminal command of the job's task, that stays up while the job works. A task's
  command gets no standard input from the service, so the service tells it through the job's inbox,
  numbered files it uploads beside the job's output (`~/coding-jobs/<job id>.<agent>.inbox-<process>-<n>.jsonl`),
  which the command feeds to the program's standard input in order and removes
  (`own_agents.inbox_reader`, ending with the program), and reads back the JSON lines the program
  writes (`~/coding-jobs/<job id>.<agent>.jsonl`). The first message is told once the program can
  take it; a follow-up's `steer` is told at once and reaches the running turn at its next step,
  `queue` waits until the program is idle, and `interrupt` stops the turn with the program's own
  interrupt, the session kept, and is told next. Once the program is idle with nothing kept for
  it, the job ends as its last turn went and the process stops; a follow-up after the end starts a
  process again on the same session. A process that ended before the turn of the last message it
  was told ended (it crashed during a follow-up) never ends the job done with an earlier turn's
  result: the job failed, or was stopped (`OwnAgentJobs._last_turn`). While it works the receipt takes its change counts and the
  artifacts saved every few looks, as Atlas's coding agent's does. Images go as images, and a
  model the user named is the program's. Neither has a way to ask: the job runs without asking
  inside the task's sandbox, and a question comes back in its last words
  (docs/adr/2026-11-07-the-users-claude-code-is-installed-on-first-use.md). Each version is the
  one its lockfile pins (`own_agents.Install.version`), never written in code.

- The user's Claude Code is Anthropic's proprietary program, so no image carries it: the release
  holds only its lockfile (`claude_code/package-lock.json`, every package's checksum), and the
  first job of a user who picks it installs it with `npm ci` into
  `~/.local/share/atlas-claude-code/<version>` as a command of the job's task, in its sandbox
  (`claude_code.py`). Its process is `claude -p --input-format stream-json --output-format
  stream-json --verbose --replay-user-messages` (each message echoed as it is taken, so the job
  knows when all were; a message told mid-turn reaches that turn as Claude Code's own "sent a new
  message while you were working"; a `control_request` `interrupt` ends the turn
  `error_during_execution`), the job's brief through `--append-system-prompt`, never a CLAUDE.md
  in the user's repository, `--dangerously-skip-permissions` with `IS_SANDBOX=1` (headless, it
  offers no tool to ask the user), `--model` when the user named one, no updates, with its settings
  and sessions in `CLAUDE_CONFIG_DIR` beside the install and the coding skills copied there as its
  user skills, so none of the user's own settings load and the repository's CLAUDE.md and skills
  do. Claude Code also loads the CLAUDE.md of every folder above its working folder as project
  instructions, the home folder's `.claude/CLAUDE.md` among them (the Docker check saw it), so
  `--settings` excludes each of those (`claudeMdExcludes`, `claude_code.outside_the_repository`).
  The user's Claude API key comes with the start and each follow-up after the end among the
  user's command secrets (`ANTHROPIC_API_KEY`, kept nowhere at rest, in the process's environment
  alone), so its model calls go to Anthropic, never the relay. Its trouble is the receipt's
  `trouble`: `not_installed`, `not_signed_in` (no key, or "Not logged in"), `bad_key` (Anthropic's
  401, caught at its first retry rather than minutes later). Tests stand a pretend Claude Code and
  npm at the far end (`tests/fake_claude_code.py`, `tests/fake_npm.py`); the real one runs in the
  Docker check against a stub of Anthropic's API, steered, interrupted and shown an image
  (`infra/cloud-computer/conformance/claude_code_job.py`).

- The user's Codex (`codex.py`, Apache-2.0) is installed the same way on first use, not in the
  image (about 412 MB that most users never run): the release holds its lockfile
  (`codex/package-lock.json`, every package's checksum), installed into
  `~/.local/share/atlas-codex/<version>`. Its own state is `CODEX_HOME`,
  `~/.local/share/atlas-codex/home`: the home folder's `.local` is one of the folders kept with the
  command-line logins (`cli_logins.HOME_FOLDERS`), so the user's sign-in there serves every later
  job and is never read by the service. The sign-in is the device sign-in (`/coding/sign-in`,
  `codex.sign_in_command`: a command of the asking task running `codex login --device-auth`, which
  prints OpenAI's link and a one-time code and ends once the user has entered it; read with
  `/terminal/status`), kept in a file (`cli_auth_credentials_store = "file"`). Its process is
  `codex app-server` (JSON-RPC lines): the command writes the handshake first and, with no kept
  sign-in, an `OPENAI_API_KEY` among the user's command secrets as `account/login/start` built from
  the variable by the command itself, with the credential store `ephemeral`, so the key is never
  written (the app server reads no key from its environment); a kept sign-in is preferred, and the
  first line says which (`signed_in`). The service then starts the thread (`thread/start`, or
  `thread/resume` after the end) with approvals `never` and the sandbox `danger-full-access`
  (Codex's own bubblewrap sandbox can't make its namespaces inside the task's sandbox, and leaves
  `.git` read-only where it can, so the task's sandbox is the guard), the job's brief as its
  `developerInstructions`, never an AGENTS.md in the user's repository, and the model the user
  named; each message is a `turn/start`, which joins a running turn at its next step (a steer; the
  documented `turn/steer` refuses once the turn has ended, which would lose a late steer), images
  as `localImage` items; an interrupt is `turn/interrupt`. Anything Codex asks its client is
  refused so it carries on. An `OPENAI_BASE_URL` among the secrets points it elsewhere (`-c
  openai_base_url=…`), which is how the Docker check reaches its stub. The coding skills are copied
  into `CODEX_HOME/skills/atlas`, its user skills. Cancel stops the process (its process group,
  SIGKILL, inside the sandbox's own process namespace), so the commands Codex started in their own
  sessions go with it. Its trouble: `not_installed`, `not_signed_in` (no sign-in and no key, or a
  401 on its sign-in), `bad_key` (a 401 on the key), the 401 caught at its first reconnect rather
  than after Codex's ten. Tests stand a pretend Codex app server at the far end
  (`tests/fake_codex.py`); the real one runs in the Docker check against a stub of OpenAI's
  Responses API, steered, interrupted and shown an image
  (`infra/cloud-computer/conformance/codex_job.py`).
