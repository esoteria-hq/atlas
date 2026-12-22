# The device line and On this Mac

The device line and what it serves, the Mac route, Glances, Obsidian and a Device's monitoring. Moved from `desktop/AGENTS.md`.

Main keeps the device line (`src/main/device/`, `WS /device`;
`docs/adr/2026-10-10-the-server-asks-the-reps-mac-over-a-line-the-mac-opens.md`) open for as
long as Atlas runs, window or not: `line.ts` dials with the token as a subprotocol (client.json
read fresh each dial), says `hello` with this Device's id, name, switches, the zone its clock
is in and, only when it is on, that the Mac route is switched on here (`mac_route: true`, left
out when off so an engine older than the Mac route still takes the hello), answers each ask
through `asks.ts`'s `answerer` (an ask for an app switched off here is refused before anything is
read; a `DeviceRefused` is sent as its refusal, any other error as `failed`), sends `connectors`
when a switch or the folders of Files Atlas may open change (`files_open`, in the hello too, only
with Files on: each folder left in that `foldersOpen` allows and opens now; found again after
each Files check, and sent only when it differs from what the engine last heard on that line), `mac_route {on}` when the Mac route's switch changes (never for a switch to what it already is), and `active` when the user uses this computer (a window focused, the screen
unlocked, the Mac woken, a Dictate or Compose key; at most once a minute), sends `timezone` when
this computer's clock moves to another zone, and redials on the chat socket's rule
(`shared/redial.ts` `lineRedials`, which the traffic line keeps too): 1 s doubling to 60 s until a
line is `ready` again, each wait less up to half of it at random (the chat socket's are exact) so
Devices dropped together don't dial back together; a dial that throws is logged and counts as a
failure. A line counts as dead when
the engine doesn't answer a dial's hello within 15 s (`ANSWER_MS`), or, once it has said nothing for
45 s (`QUIET_MS`), doesn't answer a check: the zone the engine already has, which it answers with
`ready` (the engine has no ping of its own on this line); a dead line is closed and redialled. A
line whose zone is unknown can't be checked and waits for its close. Waking, unlocking and coming
back online (`online.ts`: `net.isOnline()` read every 5 s, since main has no event for it) check
the line (`check()`): one down dials within 250 ms, its failures forgotten, one that looks open
is checked. Going to sleep (`powerMonitor`'s `suspend`) closes it (`sleep()`), so the engine lets
the Mac go at once rather than when its pings go unanswered, and nothing dials until the wake's
check. `time-zone.ts` reads that zone fresh at launch, every five minutes and on
wake (a Mac from where `/etc/localtime` points, anywhere else a new process's `Intl`, since main's
own keeps the zone Atlas launched in) and tells the line only when it moves
(`docs/adr/2026-10-12-the-reps-clock-follows-their-computer.md`). `this-device.ts` keeps the
Device's id (made once) and its switches in
`~/.atlas/device.json`, apart from `desktop-state.json` so onboarding's writes never race them
(a new Mac's starts with Files on and Desktop, Documents and Downloads in, iCloud Drive out
until the user switches it in, so the LLM wiki's first fill begins once
Atlas is set up there; a file already there keeps what it has), and names the computer (`scutil
--get ComputerName`). `mac-connectors.ts` is what the window's `window.atlas.mac` reads and
switches (only a Mac has these connectors; one entry each in `macApps`: how macOS's permission is
found out, where it is allowed, whether it can be checked at every read, and whether macOS has a
prompt for it): switching Apple Notes on
asks macOS through a probe script, which shows its Automation prompt the first time; switching
iMessage on also touches Messages through a probe script, so macOS's Automation prompt for
Messages comes then rather than on the first approved send, and without Full Disk Access opens
its System Settings page; Files opens a folder only once the user's own press asked macOS for it
(`main/full-disk-access.ts`, `foldersOpen`, `folderAsked`; kept as `folders_asked` in
desktop-state.json), or with Full Disk Access: a folder's first opening is what shows macOS's
prompt, so one never asked for waits, unopened. The presses are onboarding's Your files,
switching Files or a folder on, Settings › This Mac's Files and folders, and Allow on a chat's
waiting card; switched on while a folder stays refused, Files and Folders' page opens
(`docs/adr/2026-11-13-onboarding-asks-for-folders-and-requires-four.md`); a refusal (there, or an ask
refused for it) shows until macOS allows Atlas in. Apple Notes (`src/main/apple-notes/`): fixed
JXA scripts (`scripts.ts`) run by `/usr/bin/osascript` with the user's words only as arguments,
after `--` (osascript reads an option after the script too, so an id starting `-e` would run);
search is one `whose` over every note's name and plain text, each word in its straight and curly
spellings (`src/main/plain-quotes.ts`: Notes keeps the ’ and “ ” it typed), then the newest
looked at one by one; a note counts as shared when it or any folder it is in is, or Notes won't say; a new note
in a shared folder is refused; adding to a note holding attachments, images, tables or lists is
refused before its shared check, since setting a body may drop them; -1743 is `no_permission`. iMessage (`src/main/imessage/`):
Messages' `chat.db` opened read-only through Node's own `node:sqlite` for each ask, so Atlas.app
is what needs Full Disk Access (macOS has no prompt for it: the row opens System Settings, then
Reopen Atlas, `app.relaunch()`); texts' words from `text` or else `attributedBody`
(`typedstream.ts`), searched through every text newest first (a batch of 2,000 at a time, each word's
longest run of letters and digits checked in SQL against `text` and the attributedBody's bytes
before a text is decoded; at most 50,000 looked through before `next_cursor` hands back where it
stopped, given only to an engine that asks `full`), words matched after decoding (straight and curly
apostrophes and quotes alike, as Messages types curly ones), a conversation read a page at a
time, the next from `next_cursor`, the oldest text shown by its time to the nanosecond and then
its row, so none sent the same second is skipped,
reactions and system rows left out unless the engine asks a read `full` (`threads.ts`: each
text's guid, its tapbacks folded onto it, 2000–2999 adding and 3000–3999 taking back, the guid it
replies to, its edit and unsend times read as ms in SQL since Messages' nanoseconds don't fit a JS
number, and a group's events as what happened; columns an older macOS lacks read as none), the
attributedBody decoded whole by `typedstream.ts` (its string and the handles it @-mentions, the
old scan for the string where a blob won't decode; each text's files listed from
`attachment`, `downloaded` when its path is on this Mac), a file read by `attachments.ts`
(`imessage.attachment`: by the text's and the file's guids, its path followed to where it really
is and refused `off_limits` outside `~/Library/Messages/Attachments`, `not_downloaded` when it
isn't on this Mac, `bad_request` over 100 MiB, 1 MiB from an offset, a HEIC or HEIF picture made
a JPEG with `/usr/bin/sips` once per file, in a temporary folder removed once it is read to its
end), conversations listed by
`chats.ts` (`imessage.chats`: newest row first, by words of the name the user gave a group, any
case, or by a person in it; `imessage.activity`: each conversation's texts in a window counted in
SQL, tapbacks and group events left out), people as handles (two international numbers matched
by every digit, so another country's number ending alike is someone else; a number without its
country by its last ten digits), a person's texts found by their row before their words are
decoded; a database that won't open is `no_permission`; a conversation read says its
`service` (the contract's `ImessageService`: SMS or RCS as Messages names it, else iMessage). An approved text's files are first staged (`stage.ts`, `imessage.stage`) a chunk at a
time into Atlas's own folder in Messages' attachments
(`~/Library/Messages/Attachments/Atlas/<card>/<name>`: Messages is sandboxed and fails a file
anywhere else as Not Delivered), the card a hex id and its folder a plain folder (never a link
out), the name made safe (`safeName`: no slashes, colons or runs of dots, no leading dot, 200
bytes at most with its extension), the chunks under a hidden partial (never written through a
link) until the last; staged copies stay; a folder macOS keeps Atlas out of (Full Disk Access)
is `no_permission`. An approved text (`send.ts`) goes out through fixed
AppleScripts in Messages, the words, the files' paths and the handle as arguments after `--`
(as Notes'): a one-to-one
to its person over the service it uses (iMessage, SMS or RCS, RCS by its raw code so the scripts
compile where Messages predates it), a group to `chat id` (its guid), someone new over
iMessage; the words first, then each staged file (`send POSIX file … as alias`), a path not a
regular file inside Atlas's folder refused before anything goes; each file confirmed by its
outgoing row in `chat.db` (`attachment.filename`, as `~/…`) within `CONFIRM_MS` (10 s), else
answered `confirmed: false`, as is a file failing once something went (a failure before
anything went is Messages' refusal); the words are confirmed the same way, by an outgoing row
holding exactly them, and someone new iMessage can't reach (-1728, -1700) is sent to again over
SMS, while a conversation keeps its service. The first send asks macOS to let Atlas control Messages;
the signed app carries `NSAppleEventsUsageDescription` and the
`com.apple.security.automation.apple-events` entitlement hardened-runtime sends need
(`scripts/package-desktop.mjs`, `build/entitlements.mac.plist`). `src/main/osascript.ts` runs
osascript for both apps and reads a failure back as the app's refusal. Files (`mac_files`,
`src/main/mac-files/`): the user's files in Desktop, Documents, Downloads and iCloud Drive
(`~/Library/Mobile Documents/com~apple~CloudDocs`), each folder switched on or off in
`device.json`'s `folders_off` (a folder switched tells the engine with `connectors`, once macOS
answered for it).
Supported kinds include `.pdf`, `.docx`, `.pptx`, `.xlsx`, `.xls`, `.csv`, `.txt` and `.md`.
`files.ts` answers `files.changed` (Spotlight's window, a file changed in it or arrived since its
start, `kMDItemDateAdded`, so one copied, moved or unzipped in with an old date is read; each file
looked at again, its arrival by its status-change time: newest changed first,
50 a page, the cursor its last file's time and path, within the ask's `most_bytes` and
`most_pages`), `files.present` (here; else moved, a file
of the same size, the same name looked at first, with the same fingerprint; else gone) and
`files.fetch` (1 MiB from an offset while the SHA-256 still matches, fingerprints kept by inode,
size and times so a file sent in chunks is read through once). Listing continues through
permitted enabled folders and names missing coverage in optional `incomplete_folders`. Presence
checks omit paths whose location is unknown and name them in `unknown_paths`, rather than saying
gone. Exact fetch/scope requests recheck their current permission before sending bytes; sibling
folder denial does not block a permitted file. Older Devices may still refuse whole reads as
`no_permission`.
`filter.ts` is Filter 1 by where a file really is, so Desktop and Documents kept in iCloud Drive
go by their own switches; every ask applies it through `files.ts`'s `look`, one place. Files'
folder names, for main's refusals and On this Mac, are `src/shared/mac-folders.ts`.
Chat's asks reach the whole Mac (`docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md`):
`anywhere.ts` answers `files.search` (Spotlight over the home folder and `/Volumes`, or one
folder, its hits in `~/Library` left out unless the folder asked is in it; each hit comes with the
date Spotlight holds, so the hits are looked at newest first, a batch at a time, until one more
than a page has matched or 5,000 were looked at; kind, name and time checked again on each file, newest
first; a bounded breadth-first walk over names, never inside hidden folders, apps or `~/Library`,
when Spotlight can't search or finds nothing, and alongside it over drives Spotlight doesn't index
(`mdutil -s`); the user's words split on anything but letters and digits, case and accents folded,
`words.ts`, in the query, the walk and the name check alike), `files.list` and `files.read` (1 MiB from an offset with the file's SHA-256, refused
`changed` once it no longer matches the one the engine passes back; a file macOS keeps only in
iCloud downloaded first, `spotlight.ts`'s `downloadFromICloud`: `brctl download`, then stat each
second for a minute), each path followed to where it really is (`realpath`) and shown from
`~` or `/Volumes`. A name the engine sends meets the disk in `names.ts`, for every path these
asks and `files.scope` take: a name not there as spelled matches the one name that is the same
with every Unicode space a plain space, both in NFC (a screenshot's U+202F before AM or PM,
which the model retypes as a space); none matching is refused `not_found` with the three
closest names in the deepest folder found, never a hidden or off-limits one; `off-limits.ts` is where passwords and sign-ins are kept (Keychains, `~/.ssh`,
browser profiles, password managers, `~/.atlas` and Atlas's app data, files named as keys or
`.env`) and where macOS or a shell runs what it finds (`~/Library/LaunchAgents`, `~/.zshrc` and
the other shell startup files), under HOME and under the account's own home (`os.userInfo().homedir`,
never HOME), left out of answers and refused `off_limits` when named. The places only keys and
sign-ins use (`.ssh`, `.aws`, `.kube`, `.docker/config.json`, the keychains, browsers' profiles,
password managers) are off-limits at any depth, a project's or a copied home's too (`isSecret`),
in the background reader's Filter 1 as well; the names shared with the engine's own Device are
read from `atlas/devices/off_limits.json`. A dotfile at home that is a link keeps what it leads
to off-limits; started with a stand-in HOME
(a verify run's `--files`), everything outside that folder is off-limits too; Desktop, Documents and Downloads
are opened first (macOS's prompt) and refused `no_permission` while macOS keeps Atlas out; the
Wiki folders' switches and Filter 1 don't apply. `changes.ts` answers `files.change` on the entry itself (a link changed as a link; a folder holding
an off-limits place refused): rename, move (a file linked in, never over one that appeared;
across drives a copy, then the original to the Trash), copy (folders whole), trash (`shell.trashItem`) and make a folder; a name, never a path;
a name taken is `exists` unless `replace`, then what is there goes to the Trash first; refused for
the home folder, its own folders (Desktop, Documents, Library, …), `/Volumes` and a drive itself,
and anywhere in a connected Obsidian vault. It answers `files.write` too: chunks kept beside the
file as `.<name>.<upload>.atlas-partial` (a chunk out of order refused; a first chunk drops any
leftover of that name; `upload` hex only), linked into place with the last under a free name (" 2", " 3") or, with
`replace`, over the one there after it goes to the Trash. `kinds.ts` names a file's kind by its extension.
Commands that change the computer (`commands.shell`, `.check`, `.stop`; `src/main/mac-commands/shell.ts`;
`docs/adr/2026-11-02-atlas-runs-commands-that-change-the-users-computer.md`) run as the user with
their own environment (`/bin/zsh -l -c`, or `powershell.exe -NoProfile -NonInteractive -Command`
on Windows, where Commands is the one switch) in the folder named (home by default), in the
foreground until they end or their seconds pass, or as a background job whose output is kept for a
check; running jobs make the device line busy, so an update never installs over one, and the line
stopping stops them all. The Commands window shows its Execution on this Mac (on Windows, this computer)
(`app/connectors/ExecutionSetting.tsx`: Ask every time, Always allow, Never allow, read and set
through `mac_execution.*` for this computer), and a command's card has Never beside Always allow
(`card.never_allow`, the `never` decision).
Coding jobs (`coding.start`, `.reply`, `.stop`, `.dump`, `.pull_request`, through Commands, on a Mac only;
`src/main/coding-jobs/`; `docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md`):
`jobs.ts` runs each as one long-running job in `~/Atlas/coding-jobs/<job id>` (the app's own
files there, which the box can't write: its record `job.json`, each turn's prompt, the coding
agent's `events.jsonl` and `agent.log`, written through files the app opens for it, and
`transcript.jsonl`), never in the user's own checkout: the repository cloned into `repo` with the
user's git sign-in onto the Work branch (or `git init` for a new one), the coding agent's own
state in `state`, the coding agent run by `zsh -f` as its own process group inside `box.ts`'s
sandbox-exec profile (writes only `repo`, `state`, the temporary folders and the coding agents'
own state and caches; reads nothing Commands' box keeps from a command, `mac-files/off-limits.ts`,
but certificate bundles where tools keep them and, by any name, what the job wrote in its own
folder and its own temporary folder, as pip's certificate bundle copied to `$TMPDIR` when a venv's
ensurepip runs it from its wheel; no `sudo`; no Unix socket but its own and macOS's name
resolver's, so no daemon such as Docker's works for it outside the box, and no app opened through
Launch Services; headless Chrome runs with `--no-sandbox`; proven by
`tests/main/coding-jobs-box.test.ts` on a Mac; on Linux, inside the system's bubblewrap instead
(`linux-box.ts`, `bubblewrap.ts`), the home folder hidden but for what the job needs, proven by
`tests/main/coding-jobs-linux-box-real.test.ts`, and the job refused before anything is made when
the box can't be, there or on a Mac without sandbox-exec;
`docs/adr/2026-12-05-a-coding-job-on-linux-is-boxed-by-bubblewrap.md`) with a short list of the
user's environment read once from their login shell (`boxEnvironment`), its git settings in a
file of its own that git outside the box never reads, and a temporary folder
of the job's own, `/private/tmp/atlas-<12 hex of its id>` (`jobTemp`: short enough for a Unix
socket in it, which a folder in the job's would not be), made private before each start of its
coding agent, the start refused when a link or another's or an open folder is already there, and
kept across its turns, a Stop and Atlas quitting, so a follow-up finds the venv an earlier turn
made there, and removed with the job (`coding.remove`) or, for a Project folder job, with its side
copy once the branch it ended on is done (`clear-away.ts`), then, once done, the
branch it ended on pushed (its Work branch unless it made or renamed another, `ended-on.ts`;
leased on Atlas's last push of it, so a rewritten branch goes, and any other branch only made or
moved forward, so someone else's push is kept; `.github/` changes too) and its pull request opened with `gh pr create` when `gh` is signed in (else the branch is pushed and the end
says no pull request was opened). `coding.pull_request` reads the pull request the job last opened
with the user's `gh` outside the box, in a fresh empty 0700 folder under the pushes place removed
after, never the job's folder its coding agent wrote (`pull-request.ts`: `gh pr view --json`, and
`gh api` for its comments on lines), for news no webhook brings the engine: its state (open, draft, merged, closed)
and each comment, submitted review (a pending one is the reviewer's own and left out), comment on a
line and failed check on its head commit (a check run's failure, time-out or failure to start, a
commit status's failure or error), each with GitHub's own id (a check's: its name and that commit)
and time (`at`, ISO 8601: written, submitted, or a check's completed or else started; null when
GitHub gave none), oldest first, every word and link without sign-ins (`withoutSignIns`); a job it doesn't have, or one
with no pull request, is `not_found`, and gh failing is `failed`, so the engine asks later.
`coding.artifact` (Linux alone, whose window has no Files) answers as `files.read` does for a
screenshot or recording a job saved in its repository's `atlas-artifacts/`, which the website's
`mac_file.read` asks of the computer a Linux job ran on, and for nothing else: no link followed,
only a plain file (a named pipe refused at once), none bigger than a job's status names (25 MB
for a screenshot, 15 MB for a recording), its SHA-256 worked out once (`saved-files.ts`). Stop (taken with Commands off), a day's time limit and quitting
end its process group, every process descended from it, and any process it left working in its
folder or its temporary folder with what that started (`strays.ts`); a follow-up
told as a turn ends takes one more turn before the job ends, and one told while it is being
stopped is refused; `tests/main/coding-jobs-box-holds.test.ts`. One coding agent runs at most
`MOST_RUNNING` jobs at once, as on the cloud computer: a start past that, or a follow-up starting
an ended job again, is taken and waits its turn (`waiting`, nothing cloned yet), first come first
served, and starts on its own when one of that agent's jobs ends; a Stop while it waits ends it
stopped, never started, and the engine reads a waiting job's `coding.status` each pass until it
says it started. `programs.ts` ports the cloud
computer's drivers' command lines, the lines they are told and their parsing for the user's own
coding agents, one live session a job, its process told JSON lines on its standard input: `claude
-p --input-format stream-json --output-format stream-json --replay-user-messages` and `codex
app-server`, found on their PATH (never installed by Atlas; not there refuses the start), under
the user's own sign-in and settings, on the model the user named (`model`), the images a message
shows as images. Atlas's coding agent is OpenCode 2's server, one
per job on a loopback port (`opencode.ts`, the cloud computer's `opencode.py` ported): `opencode
serve` with the relay as its one provider and the primary agent `atlas`, whose system text is
Atlas's identity and the job's brief (so OpenCode's own prompt never reaches the model), its state
in the job's `state`, its model calls through a forwarder on loopback in the app (`relay.ts`)
that adds the newest relay token the engine sent, so the token never enters the box and a
follow-up's fresh one reaches the running server, and the forwarder's key, the user's secrets the
launch named (`secrets`) and the server's password made for each start kept only in memory and
handed only in its environment (never on its command line, which any process can
list, nor in `job.json`); the job's prompt is told in a session of that agent, its event stream
watched until the turn settles, its messages then kept as the job's `events.jsonl` and the server
stopped. OpenCode is what
`opencode-install.ts` installs on first use into the app's data folder from
`cloud_computer/coding_agent/package-lock.json` (the one platform tarball, checked against its
sha512, unpacked with `/usr/bin/tar`). A new version reaches the Mac only with a desktop
release, since the lockfile is built into the app: the first job after it downloads the new
version, and once that is in place every other version's download is deleted. It reads the same troubles the cloud computer's drivers
report: `not_installed` (the program gone at its start), `not_signed_in` and `bad_key` (Claude
Code's key; Codex's app server uses the user's kept sign-in alone); a refused key or sign-in ends a
working job at once rather than after the coding agent's retries, and a failure it didn't explain carries
the end of what it wrote. A follow-up while a job works goes as its `mode` says: to Atlas's coding
agent at its next step (`steer`, the turn changing course without starting again), after its
current reply (`queue`), or by interrupting its turn and taking its place (`interrupt`); the user's
own coding agents take the three the same way in their live process (a steer told at once reaches
the running turn, a queued follow-up is told once it is idle, and the program's own interrupt
stops the turn and keeps the session), and the job ends once the process is idle with nothing
kept. One after the end starts it again on the same session. Every status the Mac answers carries
the job's change counts (`changes`, `git diff --numstat` against the commit it started from) and
its screenshots and recordings in the repository's `atlas-artifacts/` (`artifacts`: path, image or
video, size; every one while it works, those its summary names at the end; `progress.ts`). Stop
interrupts Atlas's coding agent's turn and keeps its messages first, then kills the process
group. Each end is sent to the engine (`coding_job_ended`) and again
after every `ready` until the engine answers `coding_job_heard`; a job whose record has no end when
Atlas starts was cut short by quitting and is told as failed. Running jobs make the device line
busy, and quitting kills them. The files a start or follow-up carries (`attachments`, base64 from
the engine, which checked them) go into the repository's `uploads/` as each turn is taken
(`uploads.ts`, as the cloud computer's `coding_files.py`): a plain file name there, never over a
file, no folder on the way a link (a refused one fails the job), git told to leave the folder out,
and each listed in that turn's prompt. Atlas's coding skills (`cloud_computer/coding_agent/skills/`,
carried in the package as `coding-skills` by `scripts/package-desktop.mjs`, the repository's
folder in development) are given before each turn inside the job's folder only (`skills.ts`):
copied afresh to its `coding-skills/` as a plugin, whose `skills/` OpenCode's configuration lists
and the user's Claude Code loads with `--plugin-dir`; the user's Codex finds them in
its repository's `.agents/skills/` (beside the repository's own, never over one, left out by git),
since its own skills folder is in `~/.codex` with their sign-in. Nothing goes in the user's
`~/.claude`, `~/.codex` or `~/.config/opencode`. The packaged-app probe reports whether the package
carries them (`package-smoke.ts`).
Read-only Commands (`mac_commands`, `src/main/mac-commands/`;
`docs/adr/2026-10-23-atlas-runs-read-only-commands-on-the-mac-inside-a-box.md`): `run.ts` answers
`commands.run` by running `/usr/bin/sandbox-exec -p <profile> /bin/zsh -f -c <command>` in a
scratch folder made fresh under `$TMPDIR/atlas-commands` (where it really is) and removed after,
with only `HOME`, `USER`, `PATH`, `TMPDIR` and `TMPPREFIX` (the scratch folder, zsh's here-documents too) and `LANG`, zsh first setting a
hard CPU-time limit of the run's seconds every process inherits; answered when the command exits
(200 ms for its last output, since what it left running may hold the pipes) or at its time limit,
then `family.ts` stops every process still descended from it and the process group each one leads,
signalled until it is empty (macOS's signal misses a program being started just then); output and
errors together, past 256 KiB its first and last halves; no `sandbox-exec`, or sandbox-exec's own exit 65 ("sandbox-exec: …"), is `failed`
and nothing ran. `box.ts` builds the profile: allow by default, then deny every write but the
scratch folder, `/dev/null`, `/dev/tty` and `/dev/fd`, the network, Apple Events, every service
lookup but `opendirectoryd.libinfo` (names) and `metadata.mds` (Spotlight), signals to other
processes, and reading each of `off-limits.ts`'s places at a home folder (`offLimitsRoots`, with
Atlas's app data and `atlasHome()`), its secret places at any depth as Files refuses them
(`SECRETS`: a project's `.ssh`, a copied home's `.aws` or keychains) and its secret names
(`SECRET_NAME_PATTERNS`), in any letter case and by `/System/Volumes/Data`'s spelling. `tests/main/mac-commands-box.test.ts` proves it on a real Mac
(CI's `mac-commands` workflow); its tile asks for Full Disk Access as iMessage's does (found out
by Messages' database), since reading other apps' data needs it.
Mail (`apple_mail`, `src/main/apple-mail/`;
`docs/adr/2026-11-02-mail-app-and-contacts-are-reached-on-the-mac.md`): fixed JXA scripts
(`scripts.ts`) through osascript, the user's words only as arguments after `--`, as Notes': a
message is named by its account, mailbox and Mail's id as one JSON id; `mail.search` reads each
account's inbox (or the mailbox named) for messages received in the last days whose subject or
sender holds the words (`whose`, any case), newest first, `mail.read` its content (never opening it,
so it stays unread) up to `max_chars`, and `mail.draft` makes a reply (`reply`, no window) or a new
`OutgoingMessage`, saves and closes it, then counts the drafts with its subject before and after
(`saved` when there is one more), a reply in the account of the message it answers; nothing is
sent. -1743 is `no_permission`; its tile asks macOS through a probe script at switch-on, as Notes'.
Contacts (`mac_contacts`, `src/main/mac-contacts/`): `contacts.find` asks the Helper's
`contacts-find` (`desktop/native/contract.md`, The Mac's Contacts) and gives each number as the
card writes it (the engine reads one without its country in the user's region, never the Mac's),
refused
`no_permission` while macOS keeps Atlas out; while Contacts is on, a conversation read, search or
chat list asked `full` carries `names` for the handles it shows (`contacts-resolve`). Its tile,
off until switched on, shows macOS's Contacts prompt only at switch-on (`access(asking)`), and is
checked each read without one.
The user's Coding tool setup (`src/main/coding-tool-setup/`, under Files' switch): `coding_tools.read`
reads Claude Code's `~/.claude` and `~/.claude.json` (or `$CLAUDE_CONFIG_DIR` and its own
`.claude.json`) or Codex's `~/.codex` (or `$CODEX_HOME`): MCP connectors
by name with their transport (`stdio · <command's file name>`, `http`, a type), plugins, skills,
commands (`team:standup`) and the last 256 KB of `history.jsonl` as prompts, a slash command or
pasted stand-in left out; sessions are only counted. At most 24 setup items, then the newest
prompts up to 40; every title is one line of at most 160 characters with secrets, links, emails and
paths replaced (`shortened.ts`). The engine asks only after the user's Allow on its card
(docs/adr/2026-11-12-atlas-reads-the-users-coding-tool-setup-after-its-card.md).
The user's Project folders (`src/main/project-folders/find.ts`, under Commands' switch, on a Mac
only): `coding.projects` walks the home folder nearest-first, by name within a folder, skipping
hidden folders, `~/Library`, the off-limits places (Atlas's own folders and `~/Atlas/coding-jobs`
among them), dependency folders (`node_modules`, `venv`, `vendor`, `target`, `dist`, `build`,
`__pycache__`), macOS packages (`.app`, Photos' and Music's libraries) and links. A folder holding
`.git` is a project and its insides aren't walked; the home folder itself never is one (a dotfiles
repository). A `.git` file (a linked worktree) is followed to its own git folder for the branch and
to the shared one (`commondir`) for the origin; one leading nowhere or off-limits leaves the folder
out. HEAD and `config` are read as text, never through a link or from anything but a plain file,
and git is never run there. Only `origin`'s first `url` is read, and only a GitHub address's
owner/name is sent. Desktop, Documents and Downloads are walked only while macOS lets Atlas in
(`folderAccess`, no prompt); the others are named in `not_allowed`. The walk stops at five folders
deep, 200 projects or five seconds (`cut`).
Apps (`mac_apps`, `src/main/mac-apps/`;
`docs/adr/2026-10-30-atlas-drives-apps-on-the-users-computer-through-the-helper.md`): `apps.ts`
answers each `apps.*` ask with the Helper's matching `app-*` command (`permissions` for
`apps.permissions`), through the `Helper` `startKeys` starts (`Helper.request`; an ask before it
has started is refused as `helper_missing`), a null field left out and a drag's `start`/`end`
sent as `from`/`to`; `replies.ts` reads each reply into its contract's shape, and one in another
shape is refused `failed`. Each Helper failure is refused in the user's words: `accessibility_denied`
and `screen_recording_denied` keep their codes and name the permission (and, as `no_permission`
does, mark the tile as needing it), a stale snapshot is `changed`, a password field `off_limits`.
Its tile, off until switched on, is checked each read through the Helper's `permissions`
(Accessibility and Screen Recording both) and opens Accessibility's pane when switched on without
them. On Windows it shows too: the Windows Helper answers both as allowed, since UI Automation
asks no permission, and Windows's own failures have words of their own (`elevated_window`, an
app running as administrator, is `off_limits`; `modifiers_unsupported` is `bad_request`;
`automation_failed` and `app_not_responding` are `failed`). A test fails any error the contract
lists for an `app-*` command that `REFUSALS` has no words for. On a PC its tile says "this PC" and names Windows
apps (`ON_WINDOWS` in `api/local-connectors.ts`).
`spotlight.ts`'s `anywhereSpotlight` asks for each of the user's words as text in quotes only
(`kMDItemTextContent == "acme*"cdw || kMDItemFSName == "*acme*"cd`), a kind as its content types
(`kMDItemContentTypeTree`: `com.adobe.pdf`, `public.presentation`, `public.spreadsheet` or
delimited text, `public.image`, `public.text`, Word, Pages, RTF and ODT types, `public.folder`),
with `-attr kMDItemFSContentChangeDate` for each hit's date (mdfind answers in no order).
`spotlight.ts` runs `/usr/bin/mdfind -0 -onlyin …` (the kinds Atlas reads, up to the size asked,
`$time.iso` bounds rounded outward), `mdls -raw -nullMarker ""` for
`kMDItemNumberOfPages`, and `stat -f %Xf` for SF_DATALESS: a file macOS keeps only in iCloud, or
one stat can't vouch for, is never opened, since reading it would download it. In the window,
each app on this Mac is a tile on the Connectors page (`api/local-connectors.ts`), and its Manage
panel (`MacManage.tsx`, the built-in apps' panel) has Turn on and Turn off (an ordinary key, not
Disconnect's red: turning it on again undoes it), what Atlas does there (for Files: any file on this
Mac when the user asks), Files' folder switches ("Read Desktop") under a line saying they are what
the LLM wiki reads on its own, What Atlas reads with whether macOS lets it in, and while macOS still refuses, a macOS access group: what to allow (for Files, the folders by name)
with Open settings, Reopen Atlas beside it at once for iMessage, Commands and Apps, else Check again once the settings are open (`MacFix`; its banner shows one step at a time).
Its head, its card and its tile all say one state (`macAppState`: off, on, or kept out by macOS),
the head and card through one status (`macStatus`). Off a Mac (Commands on Windows) the panel names
no macOS: no macOS access row or group. The tiles read again when the window
gets focus, and main opens Files' folders again then. Renderer tests drive it through
`FakeComputer`'s `macApps` (none unless a test adds them), `macRefuses`, `allowMac`, `addFiles`,
`macFolderRefuses` and `macFoldersOff`.

The Mac route starts with `src/main/mac-route/frames.ts`,
the codec for the tunnel frames the cloud computer and this Mac exchange through the engine
unread (`docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md`); it and the cloud
computer's `tunnel_frames.py` both pass `cloud_computer/tests/tunnel_frames.json`
(`tests/main/mac-route-frames.test.ts`).
The switch "Route the cloud computer's browsing through this Mac" is the Browsing through this
Mac tile's Manage panel, in its Browsing group (`LocalManage.tsx`'s `RouteManage`, Research shelf, a Mac alone:
`window.atlas.mac.route` is null elsewhere; and only where a cloud computer is where Atlas browses,
by `browser.health`'s `browser`, as it carries nothing for Atlas's Chrome), off until switched on
and kept per Device as
`device.json`'s `mac_route`. While it is on, `mac-route/line.ts` keeps the traffic line (`WS
/mac-route`, the token and subprotocols of the device line) open, redialling as the device line
does (`shared/redial.ts` `lineRedials`; after an open line the engine closed with 1000, 1001 or
1012, 0.5 to 3 s at random); switching off closes it, as going to sleep does until the wake
(`sleep()`, `wake()`), so the cloud computer browses from the cloud meanwhile, and a line the
engine closed with 4409 (a
newer Mac took the route) dials again as `/mac-route?resume=1`, which the engine refuses while another
Mac's line is open, until one opens. `mac-route/streams.ts` answers each `open` with a
`mac-route/site-stream.ts` stream: ports 80 and 443 only
(`refused_port`), the host resolved here (`dns.lookup`, every address), refused unless every
address is public (`public-address.ts`: loopback, private, link-local, CGNAT, multicast,
unspecified, documentation and reserved space, IPv6 unique-local and link-local, and every IPv4
form inside IPv6 whatever it carries, `refused_address`; it and the cloud computer's
`public_address.py` both pass `cloud_computer/tests/public_addresses.json`), then a socket to each address resolved in turn until one
connects (`connect_failed` once all fail), never resolving again; the site's bytes go out only within the cloud computer's credit (its socket
paused meanwhile) and each `data` written to the site is granted back as `credit`. It carries at
most `MAX_STREAMS` (128) at once, refusing more with `too_many_streams`, and closes a stream no
bytes have crossed for `IDLE_MS` (5 minutes) with `idle_timeout`; it answers the relay's `ping`s.
`tests/main/mac-route-line.test.ts` drives it with a fake server socket, a fake resolver and a real
loopback site; `tests/renderer/mac-route-switch.test.tsx` the switch. The Screen says which route
its browser reaches sites by, from `computer.update`'s `route` (`screen-words.ts`'s `routeWords`:
"Browsing from your Mac's connection" or "Browsing from the cloud", while the cloud computer is
awake), and follows it as the engine tells the session of each change
(`tests/renderer/screen.test.tsx`).

## Glances (Mac and Windows)

A PC has Glances too, off until the user switches it on in Settings › Privacy › On this PC: a new
PC starts without `mac_glances` and is never switched on by itself, until the developer has
checked by hand that private browser windows are skipped (decided 2026-12-03). Windows asks for
no Accessibility, so the helper's grants read true there and nothing waits. The rest of this
section holds for both.

`main/glances/`: while this Mac's Glances switch (`mac_glances`,
on unless the user turns it off in Settings › Privacy › On this Mac, through
`settings/MacPermissions.tsx`; `window.atlas.mac.glances`/`switchGlances`, kept in device.json by
`device/index.ts`; a new Mac starts with it on, and one kept before gets it switched on once,
`glances_defaulted` in `device/this-device.ts`, so one turned off after stays off;
`docs/adr/2026-11-06-onboarding-asks-for-every-mac-permission.md`; Settings says Glances is waiting for Accessibility, with Open System Settings,
while it is on and Accessibility is off) is on and
Accessibility is granted (checked every 5 s, and on each read), `watcher.ts` turns on the
helper's `watch-focus` (the client turns it on again after a restart) and, 2 s after the last
focus event or click, reads the front window (`window-text`) with `never-read.ts`'s list as
`blocked`: Compose's password managers (`CAPTURE_BLOCKLIST`) plus banks, payroll, health and
sign-in pages, checked again on the reply (the helper also refuses a web browser's page it can't
place, `unknown_page`). A read of an app's signed-in site (`APP_SITES`, generated from
`atlas/app_sites.py`) is checked against the user's accounts on that app (`app-accounts.ts`): the
accounts are `connection.list`'s, read over Compose's connection when it opens and on each
`connections.changed`, none known until it answers or after a read fails (`UNREAD`), when a page
that isn't mail goes only if its address names no workspace or account. A mail page (`MAIL_PAGES`:
Gmail, Outlook on the web but for `/calendar`) is dropped unless its title or address names one of
the user's accounts on that app and no other address, so a mailbox that doesn't say which
account it is never leaves. A mail app's window is held to the same rule against the user's Google
and Microsoft accounts: a Mac mail app by its bundle id, or by its name when the helper knows no
bundle id, since a Mac app has no address (`MAIL_APPS`: Apple Mail, Outlook for Mac, Superhuman,
Mimestream, Spark and Spark Classic, Airmail, HEY, Canary Mail and Thunderbird), and a mail site
that is no app Atlas connects by its host (`MAIL_SITES`: `mail.superhuman.com`, `app.hey.com`).
A new mail app is one entry in either list. In Apple Mail and Outlook for Mac
only a mailbox window's title names the account (`Inbox – <address>` with an en or em dash, Apple
Mail's counts after it, or `Inbox • <address>`, the mailbox's name holding no colon): a message
opened in its own window is titled by its subject, so it stays on the Mac whatever address the
subject names, unless the subject has a mailbox title's very shape (`Invoice – <address>`), which
the title alone can't tell apart. Apple Mail titles a mailbox by
its account's description, `Google` or `iCloud` unless the user named it by its address, so
most of its windows name no address and stay on the Mac, a connected account's included: that is
the rule leaning to keeping, not a lost Glance. Any other page of an app goes unless its address
names a workspace or account the user didn't connect on that app: Slack's
team id (`app.slack.com/client/T…`) or workspace host against the connection's `workspace` id or
address, HubSpot's portal id (the path's second part) against its `crm_account` id (`PAGE_SIGNS`),
a Linear page's workspace key (`linear.app/<key>/…`) against its `workspace`
address, and an address in Google's `authuser=` or `/u/<address>/` or Microsoft's `login_hint=`
(`ACCOUNT_PARAMS`) against the connected addresses. An address in its title never counts; a page
with no sign (GitHub's, Notion's, Google Calendar's) goes, as does a page of an app the user
connected nothing of. Atlas's own windows (its pid) are never read, and no read starts while a
Dictate or Compose press is under way (the helper answers one request at a time). A read of
the same page (app, title, URL) within 10 minutes of its last kept one, or at least 98% like it
(Jaccard over words), is dropped (`near-copies.ts`, 100 pages remembered). The rest wait in
`$ATLAS_HOME/glance-outbox` (one 0600 JSON file each, named by time so the oldest sends first;
`outbox.ts`), sent `desktop.glances` over Compose's connection in batches of 50 every 3 minutes
and on reconnect while the switch is on, each removed only once the engine answers. A refused
batch is checked with an empty one: refused too (the switch, say), all wait; else each is sent
alone and only the ones refused are dropped, logged by id. Privacy's Forget everything holds the
outbox before `rep.forget` (`holdGlanceOutbox`: sending stops, it is emptied, and nothing new is
kept) and lets it go after, the forget failed or not (`releaseGlanceOutbox`;
`window.atlas.mac.holdGlances`/`releaseGlances`). Each 3-minute send logs `[glances]` counts
(sent, near-copies, never read, an account not connected, held while offline) to the desktop's
log, never what was read.

## Obsidian

`main/obsidian/connection.ts` owns the native selected-vault connection. `device/local-connectors.ts`
binds it and Mac switches to IPC, `local-apps.ts` builds device handlers. `notes.ts` searches
(straight and curly quotes alike) and reads,
`write.ts` makes optimistic edits, `commit.ts` captures and publishes without clobbering newer
saves, and `recover.ts` restores interrupted publications on demand. `vault.ts` checks descriptors
and paths before bounded UTF-8 reads; `hidden.ts` batches Windows Hidden metadata per ask.
`notes.ts` serializes asks so a read never recovers an active write. These run on Mac and Windows; renderer calls only `window.atlas.obsidian`.
`ThisDevice.obsidianVault` persists locally; disconnect retains the path to keep it excluded from
Mac Files background reading. Obsidian's Manage panel on the Connectors page (`LocalManage.tsx`)
chooses the vault, shows it in its Vault group with Change vault, and disconnects it behind
the panel's confirm; the test bridge has no Obsidian unless a
test gives it one. No plugin, Obsidian process, scan job or ingestion is needed. Notes are at most 1 MiB;
creates never overwrite and edits preserve unrelated text, frontmatter and wikilinks.

## A Device's monitoring

The existing Account Device cards show SourceMonitoring alongside their availability; connection
management retains product monitoring separately from sign-in. Neither surface treats a Device
being online or an account being connected as an installed background monitor.
