# Coding jobs and the model relay

The model relay and its tokens, coding jobs on the cloud computer and the user's Mac, what a job can reach, their pull requests and Stops, GitHub's news and routines, and why GitHub's words are never the user's. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

## The model relay

Atlas's coding agent on the cloud computer calls Atlas's model through the engine
(`api/model_relay.py`): `POST /model-relay/<profile>/v1/responses`, the Responses wire, reached
through the gateway's door of that name (`model_relay_route.py`,
`docs/adr/2026-11-07-atlas-s-coding-agent-reaches-the-model-relay-through-the-gateway.md`), so the
cloud computer holds no model key. `RequireProfileToken` lets it through; the call's own token is
a coding job's (`store/coding_job_tokens.py`: minted per job with the task that launched it, only
its SHA-256 kept, revoked at the job's end or its task's Stop), and a wrong, revoked or lapsed one
gets a 401 and nothing sent. A token lives 15 minutes (`LIFETIME`) past its minting or last
renewal, and is renewed each time the engine sees its job working: a recovery pass's read of the
receipt (`coding_jobs.observed`), or, for a job on the user's Mac, that Mac on the device line
(`coding_jobs.renew_on_the_mac`). A token that lapsed while its job still ran (a Mac asleep, a
cloud computer the engine couldn't read) is renewed the same way, so the running coding agent's
own token works again and nothing new has to reach it; only a revoked one stays ended. OpenCode's
environment, which the job's repository code inherits, holds the token, so a copy taken out works
only minutes once nothing renews it. A call
may offer the model plain function tools only (the coding agent runs them on its own side); one
naming any of the API's own tools (web search, code interpreter, MCP, a computer) or forcing one
gets a 400, since those would act on Atlas's key. The call goes where a run's call would
(`OpenAITransport.relayed`): the user's own model key from Settings › Model while it works, else
the default model as the engine started with it on the key file's key; on the user's Claude or
ChatGPT subscription with no key it gets a 503 saying a coding job still needs an AI key
(`subscription_choice.CODING_NEEDS_A_KEY`); a launch or follow-up of Atlas's coding agent asks
the same first (`ToolContext.relay_refusal`, `coding_job_asks.without_a_model`), so there nothing
starts: no relay token, no ask to the Mac or the cloud computer. A job on the user's own
Anthropic or OpenRouter key calls the relay's Messages door instead (`/v1/messages`, a Mac job
only: the cloud computer's coding agent speaks the Responses API, and goes on the key file's key
beside such a key; a Mac job's start and follow-ups name the API in `CodingRelay.wire`, from
`OpenAITransport.coding_wire`): each call is passed through on that key and model
(`OpenAITransport.relayed_messages`), with only the coding agent's own tools, reserved, traced and
recorded the same way. A Responses call goes with the run's effort, `store: false`
and the API's own needs (DeepSeek's
placeholder thought leading each assistant turn OpenCode resends without its reasoning, a turn
that only said something included, its anonymous user id);
it is reserved against the job's task (`allowances`, so a stopped task gets a 403 and a spending
cap holds), traced, and its usage recorded as `coding_job`, priced at nothing on the user's own
key. While an invited guest's Model allowance is used up a call on Atlas's key gets a 402 and nothing sent, so the job ends failed, its end saying that
it stopped for the allowance and how to carry on (`store/coding_job_allowance.py`). Only streamed calls are relayed. The
engine's client for the cloud computer's coding routes is `integrations/cloud_computer_coding.py`
(`CloudComputer.coding_jobs`; `status_if_awake` reads a receipt without claiming the task, so a
stopped task's job reads too, and `cancel` and `cancel_if_awake` end a job as its task without
claiming it, since the cloud computer refuses a claim of a stopped task).

## Coding jobs

Atlas hands repository work to a coding agent with `CodingAgent` (`tools/coding_agent.py`,
`docs/adr/2026-11-07-atlas-hands-repository-work-to-coding-agents.md`). Each coding agent is a
driver behind one interface (`integrations/coding_agents.py`: start, status, transcript, reply,
cancel, result, work); Atlas's coding agent is the first. A launch mints the job's relay token
and gets the relay's address from the route broker (`op: model_relay`, built from
`/etc/atlas/server-url` and the profile's name), or from config.yaml's `model_relay:` where no
broker runs (a developer's tunnel, tests). The job's repository comes from one function,
`tools/coding_repositories.py`: only a Repository the user picked (`repo`, owner/name), its default
branch (or the launch's `starting_ref`) with all its history fetched by the engine over git's smart HTTP with the GitHub
connection's token (`integrations/github_git.py`), bundled in a throwaway repository of the
engine's (`integrations/git_scratch.py`), uploaded and cloned into `~/coding-jobs/<job id>` with no
remote and the user's GitHub name and no-reply address for its commits; or, for `new_repo`, a new
project: an empty repository there, off GitHub until the user names it in a question card and
`publish_repository` makes it private on their GitHub and pushes its history as
`main` (`docs/adr/2026-11-12-a-new-project-is-published-only-on-the-users-answer.md`). Where it
came from is
`store/coding_job_repositories.py`. When a job in a picked Repository ends done, the server (the
recovery pass, or the run's own `get`) reads the cloud computer's bundle of its Work branch, checks
it (only the Work branch, never forced, nothing under `.github/`), pushes it and opens or
updates its pull request from the job's title and summary, a draft when the launch asked, saying
its code runs in the Repository's CI, with no card (`connections/coding_job_github.py`,
`docs/adr/2026-11-07-a-coding-jobs-pushes-go-through-the-server-and-its-pull-request-needs-no-card.md`);
the result carries `pr_url`, or `not_pushed` saying why nothing was. A GitHub that doesn't answer
leaves the end unkept, tried again on the next pass. The run waits on the job as on a
background command: `store/coding_jobs.py` (a row per job, wait `coding-job`, its end revoking the
job's tokens), read on each recovery upkeep pass by `api/coding_job_notices.py` while the machine
is awake, woken by `coding_jobs.wake` (also for a task waiting on its background commands), and
told in the Task note or on the newest tool result by `harness/coding_job_news.py`. Only the
user's Stop ends following a job: one whose turn is over before it ended (a turn that answered,
as when the user allowed the job on its card, failed, or was cut short) is read all the same, its
card follows it, and each pass `chat_wakes.coding_job_ends` hands its end
(`coding_jobs.ends_unheard`, wherever it ran) to the chat's turn going on or a hidden turn of
Atlas's own (`chat_wakes.turn_to_tell`, which GitHub's news of a job uses too),
so the chat hears when its job ends. The hand-over moves only the task told
(`task_id`): every ask of the cloud computer names the task the job runs as (`runs_as`, the one
that launched it or took it over with a follow-up), which the cloud computer holds it for, so the
chat's later follow-ups, dump and the card's Open reach it. Every read of a receipt keeps the end
the same way (`coding_job_notices.kept`: a done job's work pushed and its pull request opened
first), the card's Stop included, whose cancel may answer an end that came just before. `tasks.stop`
drops the jobs' news and ends their tokens, and each job it dropped before it ended owes a Stop
where it runs until one lands (`coding_jobs.stops_due`, `stop_sent`), sent straight through its
driver by `api/coding_job_stops.py`: `/coding/cancel` as the job's own task on the cloud computer
(never left to the task's revocation there, which reaches only a task whose lease it still holds),
`coding.stop` to its Device on the Mac, Claude Code and Codex the same as Atlas's coding agent.
Every way a task stops goes through it: the chat's Stop and `task.stop` send at once, and the
recovery upkeep pass sends what is left each time, a task the engine stopped itself (recovery, a
brief past its time) included; a cloud computer asleep or a Mac away is tried on the next pass,
never woken. A launch the user's Stop cut short keeps its job stopped, its token ended and its Stop
owed (`coding_jobs.stopped`), since the start may have landed. The card's Stop and `CodingAgent`
cancel end the job directly too, each keeping what the cancel answers as any read is kept. A follow-up (`CodingAgent` reply) to a job whose turn ended sets it working
again for the replying task (`coding_jobs.followed_up`: the row and its Repository move to that
task, the kept end is cleared, a fresh token minted), so that run waits on it and its next end
replaces the first, pushed again to the same pull request; the card goes back to working. The end
names the job's full transcript, written on the cloud computer (`transcript`, in the wake and
`get`). The result's shape is the leaf `atlas/coding_job_results.py`; the coding agents and
places a job keeps, and what each coding agent is (its name, whether it goes through the model
relay, the command secrets it is given, whether it signs in on the cloud computer), are one table
in the leaf `atlas/coding_agent_kinds.py`, read instead of switching on the bare names. Each job is a
Trail record (`store/trail_coding_jobs.py`, origin `coding_job`). A job's row keeps its launch step
and how it stands as last read (`state`: waiting its turn, starting, working, how it ended, or
stopped once its task was), and every change to that goes to the one listener `coding_jobs.show_changes_with` installs:
the job's card in its chat (`api/coding_job_cards.py`). The user's Claude Code and Codex share a
second driver (`integrations/coding_agents.UsersCodingAgent`): no relay and no token (on a reply
too), the user's command secrets with its start and follow-ups, its trouble told in words offering
Atlas's coding agent (and, for Codex, its sign-in on the cloud computer,
`tools/coding_agent_sign_in.py`; on a Mac, the command that signs it in there, and the cloud
computer only when the profile has one); which
coding agent a job goes to, and where the user's own runs, is the user's word kept in
`store/coding_agent_choices.py` (`tools/coding_agent_choice.py`).

A job on the user's Mac (`where: mac`, any coding agent; `tools/coding_on_the_mac.py`,
`docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md`) is the desktop app's, on a Mac
or, since 2026-12-05, a Linux computer (the AppImage, which boxes it with bubblewrap,
`docs/adr/2026-12-05-a-coding-job-on-linux-is-boxed-by-bubblewrap.md`; `where` stays `mac`, the
stored word for a computer of the user's, and `coding_agent_kinds.TAKES_CODING_JOBS` names the
platforms). A launch naming no computer goes to the one with Commands on the user used last of
those that take a job (`computer_commands.chosen_computer`'s `preferring`), before a Windows PC
used later; the gate and the card's hold pick it the same way. What the model reads names that
computer: words written of a job's computer fill their `{computer}` with
`files_computer.coding_computer`, "Linux computer" (or "Mac or Linux computer") by the platforms
whose app has Commands on, the job's own platform in its brief; on a Mac it reads "Mac". The job
card carries `computer` ("Mac" or "computer") for its "On your …". It is asked
over the device line through Commands (`coding.start`, `.reply`, `.stop`, `.dump`), it runs in
`~/Atlas/coding-jobs/<job id>` with the user's own GitHub sign-in, so the server pushes nothing,
and it has a `coding_job_repositories` row only once its pull request is confirmed (below). Its row has `place` mac and the
Device it runs on (`device_id`); the recovery pass never reads it (`coding_jobs.following` is the
cloud computer's). The Mac tells its end (`coding_job_ended` on the line, `api/device_ws.py`), taken
only from that Device by `api/mac_coding_jobs.ended_with`, kept and woken as a cloud computer job's
end. The upkeep pass (`task_recovery._upkeep`, `mac_coding_jobs.follow`) renews the relay tokens
of the jobs on a Mac on the line, reads how each job waiting its turn there stands
(`coding.status`) until the Mac says it started, takes a job no Mac told the end of by its time limit as ended,
unknown (the Stops a Mac owes are `coding_job_stops`', above); an end whose launching chat turn already completed goes to the chat as any
job's does (`chat_wakes.coding_job_ends`, above). With GitHub to ask, the
same pass reads the pull request each end names (`coding_jobs.mac_pull_requests_unchecked`,
`pr_checked`) and keeps its Repository and number as the server's own are kept
(`coding_job_github.opened_on_the_mac`): only a picked Repository, and only when GitHub says the
pull request's head is the branch the job ended on (its Work branch unless it made or renamed
another) in it; GitHub not answering is tried again next pass.
GitHub's news of it then reaches the job's run, which follows it up on the Mac. A pull request it
keeps no Repository for (one the user didn't pick, where the GitHub App isn't installed, or a
Self-hosted Atlas with no GitHub connection) gets no webhook, so the same pass reads it through the
job's Mac instead (`api/mac_pull_requests.py`, `store/mac_pull_request_reads.py`): while that Mac
is on the line and the job isn't dropped, at most every three minutes (`READ_EVERY_S`; each read is
two of the user's GitHub requests), it asks `coding.pull_request`, which the desktop answers with
the user's own `gh` outside the job's box. Each comment, submitted review, comment on a line and
failed check is kept once as a GitHub receipt with no connection (delivery id
`mac:<job id>:<kind>:<GitHub's id>`), its news in the webhook's own words
(`github_events.news`), and `github_event_wakes` tells it as it tells a webhook's. The first read of
a pull request keeps with no news what was already there when the job ended: an item GitHub dates
before the job's end (`coding_jobs.ended_at`, kept when the end is), less `SKEW_S` (two minutes,
for GitHub's clock and the engine's), or with no time, or any item of a job ended before the end
time was kept. What came after, a check that failed in the minutes before the first read, is told. A merged or closed pull request, or a
job the Mac no longer has (`not_found`), is read no more, and the job's card shows how it stands; a
Mac that doesn't answer, or whose `gh` can't read it now, is asked on a later pass. A job working
again after a follow-up isn't read until it ends. The card's Stop asks the Mac at once.

`CodingAgent`'s `projects` (`tools/coding_job_reads.py`) asks the Mac with Commands on that a job
would go to (`coding_on_the_mac.the_mac`, a Mac or a Linux computer; a Windows computer is asked
nothing) for the user's
Project folders (`coding.projects`, a read), and gives the model each one's name, path, branch and
the GitHub repository its origin names, labelled as others' words, saying when the walk was cut or
macOS kept Atlas out of a folder.

A Mac job may work in a Side copy of a Project folder
(`docs/adr/2026-12-03-a-coding-job-on-the-mac-works-in-a-side-copy-of-a-project-folder.md`):
`CodingAgent` launch with `folder` (exclusive with `repo` and `new_repo`; a cloud launch with one is
refused), or with a `repo` the user never picked, which `coding_on_the_mac._where_it_works` turns
into the one Project folder whose origin names it (`coding.projects`, asked before the card; none
or several are said, and nothing starts). A picked Repository is cloned as before, its Work
branch from the launch's `starting_ref` as on the cloud computer (the origin's branch of that name,
its pull request into it; else a tag or commit the clone has; a ref it hasn't fails the job before
its coding agent runs; `desktop/src/main/coding-jobs/clone.ts`). `coding.start` carries `folder`
and `starting_ref`; the job keeps the folder in `coding_jobs.folder` and the
project's name in `repo`, so `Job.project` names the project and its folder for the model, and its
card the project's name alone. The approval card has a Folder line. The desktop checks the folder
and makes the side copy (`desktop/src/main/coding-jobs/side-copy.ts`), its box writes all of the
project's git folder but its settings, hooks, `info/`, submodules' git folders, alternates, each
worktree's pointer files and lock, the folders above those, the user's checkout's `HEAD` and
`index` and other worktrees', each checked-out branch's ref and the folders above it, and
`packed-refs` (`box.ts`, `projectGitRules`), so git works there as anywhere but rewriting
`packed-refs` (deleting a packed branch or tag, `git pack-refs`, packing refs in `git gc`), as in
a Linux box; the end's `not_pushed` says where the branch is when nothing opened a pull request, and
`pushed_users_commits` how many of the user's own commits the branch's first push took to the
origin, which the end's notice tells the model (`harness/coding_job_news.py`) and `get` shows
(`tools/coding_job_views.py`). `CodingAgent` delete of a Mac job (`coding_job_asks.delete`)
stops it if it works, then sends `coding.remove` (`coding_on_the_mac.remove`): the desktop removes
the job's folder, a clone's or a new project's too, and a Project folder's git prunes the side
copy (`desktop/src/main/coding-jobs/clear-away.ts`); a Mac that doesn't answer or refuses leaves
the job undeleted, saying so. The Work branch stays in the project. The desktop also clears away,
at its start and hourly, the side copy of each finished job whose branch is done (the one it ended on: gone, merged,
its pull request merged or closed, or gone from the origin it was pushed to), keeping the job's
record and transcript; the engine isn't asked.

GitHub tells Atlas of its changes (`capabilities.TELLS_OF_CHANGES`). The GitHub App's one webhook
reaches each profile through the gateway's shared GitHub door, by the App's installation: the route
broker routes each installation the user's sign-in reaches (`op: github`,
`connections/instant_github.py`) to the connection's own route (`store/github_events.py`).
`api/github_events.py` checks `X-Hub-Signature-256` with `GITHUB_APP_WEBHOOK_SECRET` from the key
file, drops other installations and unpicked Repositories, and keeps every other delivery once as
a receipt. One on a coding job's pull request (`coding_job_repositories.with_pull_request`) brings
its run news when CI failed (a failing check run, or a failing check suite with no check named
yet), a review was submitted or a comment written, but not for the server's own push and pull
request or a comment or review the App itself made (`performed_via_github_app`).
A Mac job's pull request no webhook reaches is read through its Mac instead (above), its receipts
going the same way. `api/github_event_wakes.py`, each pass, gives the news to the job's task (woken from its
`coding-job` or `background-command` wait), or, once that task ended, to the chat's turn going on,
or to a hidden turn of Atlas's own in the chat. A job a routine's run launched goes, once that run
ended, to the routine's next run (`scheduler.enqueue` with `github:<delivery id>`, so the delivery
starts the routine once whichever way it comes), whose `CodingAgent` reaches every job its routine's
runs launched (`coding_jobs.launched_here`) and takes the job over, naming the earlier run's session
(`from_session_id`); a routine deleted, paused or off sets the news aside with why
(`github_event_receipts.set_aside`), a row on the Trail (`trail_coding_jobs.news_set_aside`).
`harness/github_event_news.py` tells it, with the request to follow the same job up with `reply`
without asking.

Every receipt is also read for routines (`api/github_routines.py`, its own loop; one the Mac read
names no connection and matches none): a routine whose
trigger is `github` (`GitHubTrigger`: one picked Repository, by its connection and id, which
`UpdateRoutine` looks up when it saves; its events, `pr-opened` to `ci-failed`; and its
filters `pr`, `user_allowlist`, `ci_branch`) starts a run for each delivery it matches, with the
occurrence `github:<delivery id>`, so a delivery starts each routine once; the run is given the
event's own data, labelled as data (`scheduler._what_changed`). CI is a check suite settling;
`user_allowlist` gates the pull request's author on pr-* and comment events, the reviewer or the
author on review-* events, the assigner on issue-assigned, and never CI. The App's own comments
and reviews start nothing. A routine on one pull request whose run a merge or close started (or
joined) is deleted once that run ends, through `api/routines.delete` as the Routines page does
(restorable; its runs stay in its history and on the Trail). A
receipt is looked at once (`github_event_receipts.routines_at`), again on the next pass only
while the queue is full.

GitHub's words are never the user's: a routine's run a delivery started or joined (its occurrence `github:<delivery
id>`, the follow-up run of a routine's coding job among them) and a turn of Atlas's own that
GitHub's news started count as woken by someone else's message (`observations.OUTSIDE_DELIVERIES`
and `github_events.woke_atlas`, read by `observations.woken_by_an_outside_message`), so each
routine change they make waits on its Allow or Deny card. Their `CodingAgent` follow-up of their
own job goes with no card, and the babysit routine's own deletion on merge or close is the
engine's, not the run's. A chat turn the user started that hears the news stays theirs.

## What a coding job can reach

The `code-changes` skill tells Atlas these four answers in the words it gives the user.

**Files and network on the cloud computer.** Every command of a job runs as the terminal's user
(`cc-terminal`, `infra/cloud-computer/provision.sh`) in the task's bubblewrap sandbox, which
binds the whole home folder, `/data/home`, read and write (`terminal.LocalTerminal._launch`,
`terminal_sandbox.InHome`). So a job can read and change any file there, other tasks' files and
other jobs' folders included. Atlas's jobs share this one home folder. A
coding job's sandbox puts an empty, throwaway folder over each of the 14 folders where
command-line tools keep their sign-ins (`cli_logins.HOME_FOLDERS`: `.config`, `.local`, `.ssh`,
`.aws`, `.docker`, `.kube`, `.azure`, `.gnupg` and the deploy tools' own) and binds back, read and
write, only the coding agents' state (`terminal_sandbox._coding_job_logins`,
`cli_logins.CODING_JOB_FOLDERS`, each by `--bind-fd` in `terminal_sandbox.sandbox_arguments`).
That list is the four folders of the three coding agents, whichever agent runs the job:
OpenCode's sessions and its state, and the installs of the user's Claude Code
(`.local/share/atlas-claude-code`, `claude_code.HOME_FOLDER`, its settings in `config` there) and
Codex (`.local/share/atlas-codex`, `codex.HOME_FOLDER`, whose `CODEX_HOME` holds Codex's
`config.toml` and its sign-in, `auth.json`). So any job, Atlas's own included, can read or change
Codex's sign-in and change the Claude Code or Codex program itself. Atlas reinstalls a program
only when the lockfile in its install differs from the one Atlas ships or its binary is missing
or not executable (`own_agents.install_or_mark`). A job that changes the program's files and
leaves it executable trips neither (`-x` checks the permission, not the contents), so a later
job of that agent runs the changed program, with the user's `ANTHROPIC_API_KEY` or
`OPENAI_API_KEY` in its environment (`coding_agent_kinds.KINDS`).
A sign-in a tool keeps
anywhere else in the home folder, such as `~/.cargo/credentials.toml` or `~/.pypirc`, stays
readable. No command sees the saved sign-ins or the password managers' state. Its network is the
public internet: the firewall refuses that user private and link-local addresses (the cloud's
instance metadata among them) and loopback, but for the local proxy and DNS to each name server
`/etc/resolv.conf` lists, often at a private address (`infra/cloud-computer/cloud-computer.nft`,
`infra/cloud-computer/network_rules.py`). OpenCode's rules (`opencode.PERMISSIONS`, and
`PERMISSIONS` in `desktop/src/main/coding-jobs/opencode.ts`) allow everything, then refuse a
folder outside the repository and refuse its read tool a `.env` file. They are rules on
OpenCode's own tools, not a boundary: its shell can still read a `.env` file, and a program a
command runs can open any path. The user's own Claude Code and Codex run with no such rules
(`--dangerously-skip-permissions`, `danger-full-access`). So for every agent the sandbox is the
boundary, here and on the Mac.

**Files and network on the user's Mac.** A job runs in `~/Atlas/coding-jobs/<job id>` inside a
`sandbox-exec` profile that starts from `(allow default)` (`desktop/src/main/coding-jobs/box.ts`,
`jobBoxProfile`). It reads what the user can read, except Atlas's own folders (its app data and
`~/.atlas`: `atlasFolders`, `desktop/src/main/device/index.ts`), the secret places
`desktop/src/main/mac-files/off-limits.ts` lists at any depth, as Files refuses them (`SECRETS`:
the names shared with the engine in `atlas/devices/off_limits.json`, among them `.ssh`, `.gnupg`,
`.aws`, `.azure`, `.kube`, `.docker/config.json`, `.config/gcloud`, `.netrc`, `.git-credentials`,
and the keychain's files, the profiles of Safari, Chrome, Arc, Brave, Edge and Firefox, the
folders of 1Password, Bitwarden, Dashlane, Keeper and LastPass), so a project's `.ssh` or a
copied home's `.aws` too, the places it lists at the home folder alone (`offLimitsRoots`:
`.docker`, launch agents and shell startup files), files named like secrets (`.env`, `.pem`, SSH
keys; certificate bundles excepted) outside its own folder, and gh's and git's stored sign-ins
(`SIGN_INS`: `.config/gh`, `.config/git/credentials`). A name is matched whole, so a project's
`.docker/Dockerfile` stays readable. The list names those apps alone: Chrome Beta and Canary,
Chromium, Vivaldi, Opera and 1Password 7 (`com.agilebits`) stay readable, and so do other tools'
sign-ins, `~/.npmrc` among them.
`~/Atlas` is not one of Atlas's own folders here: every job's folder in `~/Atlas/coding-jobs`
stays readable to later jobs, with its repository, its OpenCode state (`state/opencode`,
`atlas-agent-turns.ts`) and the events and transcript the app writes there (`jobs.ts`,
`keepMessages`, `finish`), all but files named like secrets. A job of the user's own Claude Code
also reads the keychain's files at the home folder (a copy elsewhere stays unreadable) and may run
`/usr/bin/security`, with which Claude Code reads its own sign-in (`KEYCHAINS`, `jobBoxProfile`;
`desktop/tests/main/coding-jobs-box.test.ts`).
gh may keep its token in the keychain, so such a job may reach it; that is still to check on a
real Mac. A job writes only in its repository and state folder and these places (`writable` in
`jobBoxProfile`, `OWN_STATE`, `OWN_FILES`):

- the temporary folders: `/private/tmp`, `/private/var/tmp` and the folder that holds the user's
  temporary folder, `/private/var/folders/<id>` (`dirname(temp)`). That folder holds the user's
  cache folder `C` and macOS's per-user folder `0` beside the temporary `T`, so a job writes the
  cache too, clang's module cache among it (`desktop/tests/main/coding-jobs-box.test.ts`);
- `/dev`;
- `~/.claude` and `~/.codex` whole and `~/.claude.json`, which hold the user's Claude Code
  settings, hooks and skills and Codex's `config.toml` and `auth.json`;
- `~/.local/share/claude` and `~/.local/state/claude`, where Claude Code's native install keeps
  its own program;
- the build tools' folders: `~/Library/pnpm` (pnpm's home on macOS, where its global programs
  go), `~/.cache`, `~/.npm`, `~/.bun/install/cache`, `~/.yarn/berry/cache`, `~/.cargo/registry`,
  `~/.cargo/git`, `~/go/pkg/mod`, `~/.gradle/caches`, `~/.m2/repository`, `~/Library/Caches` and
  `~/Library/Developer`, which hold code that later builds run.

So a job can change what the user's own agents, Claude Code's program and later builds run,
outside any box. It may also make empty folders, two deep, in `~/Library/Application Support`
(`BROWSER_FOLDERS`), never in Atlas's own. Its network is the Mac's: the box refuses Unix sockets
alone (all but macOS's name resolver's and the job's own), so it reaches the local network and
the Mac's own loopback services over TCP. It can't run sudo, open apps or send Apple events,
and it can't start a separately installed git credential helper (`CREDENTIAL_HELPERS`: a
program named `git-credential-*`, such as osxkeychain or Git Credential Manager). git's
built-in store and cache helpers run as `git` itself, so they aren't stopped; the store's default
files stay unreadable (`SIGN_INS`). A job
of Atlas's coding agent can't read the skills folders above its job's folder either
(`skillsAbove`), the user's `~/.claude/skills` among them; the user's own coding agents keep
theirs.

**Files and network on the user's Linux computer.** A job runs inside the system's bubblewrap
(`desktop/src/main/coding-jobs/linux-box.ts`, `linuxBoxArgs`;
`docs/adr/2026-12-05-a-coding-job-on-linux-is-boxed-by-bubblewrap.md`), which can't hide a file by
its name, so the box shows the system read-only and the home folder empty, then binds back only
what the job needs: its folder read-only with `repo` and `state` writable, Atlas's coding agent's
program, the PATH's folders in the home folder and the language managers' folders read-only, the
build tools' caches (`CACHES`) writable, and the user's own coding agent's state (`AGENTS_OWN`)
writable for that agent alone, never for Atlas's coding agent. Nothing off-limits is bound back,
and a secret place just inside a folder that is gets hidden again. `/tmp`, `/var/tmp`, `/run`
(the user's session, its SSH and GPG agents and D-Bus, and Docker's socket), `/media` and `/mnt`
are throwaway folders, with the job's temporary folder and systemd-resolved's folder bound back.
The network stays. A Project folder's git folder is a throwaway folder with `objects`, `refs` and
`logs` bound back writable and the rest read-only (`projectGit`), so nothing git outside the box
runs or follows can be written there; deleting a branch or tag, renaming a branch and `gc` fail in
the box. A pid namespace holds everything the job starts, so its Stop needs no stray hunt
(`job-box.ts`, `JobBox.holdsAll`). No bubblewrap, or one the system won't let make a box (`bubblewrap.ts`),
refuses the job before anything is made, naming the install command for the user's Linux.

**Secrets.** A saved secret reaches a job only by name: `secret_names` on the launch, for
Atlas's coding agent alone, looked up in the Vault-sealed store (`tools/coding_job_launch.py`,
`_named_secrets`; `store/cloud_secrets.py`) and sent with the start and each follow-up
(`coding_job_asks.reply`). It refuses a secret named like a GitHub token (`_GITHUB_TOKEN`:
`GITHUB_TOKEN`, `GH_TOKEN`, `GH_PAT` and the like), by its name alone: a token saved as
`DEPLOY_TOKEN` goes, though `credential_shapes.py` knows a GitHub token's shape. The cloud
computer sets them in the job's environment and hides their values in the job's receipt and
transcript (`coding_receipts.Receipts.hide`). It holds the values in memory only, so a job a
service restart recovers (`recover`) saves them unmasked until a follow-up serves it again. What
the job writes itself keeps them as written: OpenCode's session store
(`~/.local/share/opencode`, on the data disk, which every later job reads and writes) keeps tool output
unmasked. The Mac app holds the values in its memory only (`desktop/src/main/coding-jobs/jobs.ts`,
`secrets`) and masks nothing: OpenCode keeps its state in the job's folder, and the app writes
OpenCode's messages, tool output included, to `events.jsonl` and `transcript.jsonl` there
(`keepMessages`, `finish`), where later jobs read them. The engine masks every opened value in
what it shows the model (`credential_values.remember`). The user's own Claude Code or Codex gets
only its own key and base address (`coding_agent_kinds.KINDS`, `coding_agent_choice.secrets_for`);
on the Mac, of the user's exported variables, only a short shared list (paths, language, proxy,
certificates) and its own sign-in's (`boxEnvironment`). Atlas's coding agent holds no model key:
it calls the model relay with a token that ends with the job (`store/coding_job_tokens.py`; on
the Mac the token stays in the app, outside the box, `desktop/src/main/coding-jobs/relay.ts`). A
`.env`-style file is refused as an attachment (`cloud_computer/cloud_computer/coding_files.py:168`,
`tools/coding_attachments.py:119`).

**GitHub.** The GitHub connection is a sign-in to Atlas's GitHub App with an expiring user token
(`docs/adr/2026-10-11-private-github-work-keeps-credentials-on-the-server.md`). It sees the
repositories of the App's installations the user can reach (`connections/github.py`,
`available`), and the server uses it for a job only on the Repositories the user picked from
them, checked again before every request (`coding_job_github.picked`, `github_work.scoped`).
With it the server fetches the starting branch, pushes the job's Work branch `atlas/<job id>`,
never forced and never with a change under `.github/`, and opens or updates its pull request
(`connections/coding_job_github.py`: `checkout`, `_push`, `publish`). `publish_repository` makes
a new project a private Repository on the user's account and pushes the job's work as its `main`
(`made`, `published_as_new`). The code asks for `repo_name`, `visibility: private` and
`confirm: true`; that the user named the Repository first is the model's instruction
(`tools/coding_agent.py`), not a check. The token never leaves the server. On the Mac the app
clones a picked Repository (`tools/coding_on_the_mac.py`, `_picked_repository`) and pushes with
the user's own git and `gh` sign-in, outside the job's box, to that Repository or a Project
folder's origin, and publishes no new project. It pushes the branch the job ended on (its Work
branch unless the job made or renamed another), and none of the server's rules hold there: the
branch goes whatever it changes (`.github/` too) and however
the job rewrote it, leased on the commit Atlas last pushed it at (`--force-with-lease`, kept in
the job's record), and a branch Atlas didn't push last only made or moved forward, so nobody
else's push to it is overwritten
(`desktop/src/main/coding-jobs/push.ts`,
`docs/adr/2026-12-03-a-coding-job-on-the-mac-works-in-a-side-copy-of-a-project-folder.md`). The
cloud computer's jobs keep the server's rules. These rules bind Atlas's own pushes, not the job. A job itself can clone any public repository over the
internet, and reach any repository a token it is given or finds opens: one saved under a name
`_GITHUB_TOKEN` doesn't catch and named in `secret_names`, one a tool keeps outside the emptied
or off-limits folders, or, in a Mac job of the user's own Claude Code, gh's token in the keychain
(unchecked).
