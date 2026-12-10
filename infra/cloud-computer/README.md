# infra/cloud-computer: each user's cloud computer

The machine Atlas's browser and terminal run on, one per user. It holds none of the user's
connector tokens (`docs/adr/2026-10-10-each-rep-has-a-cloud-computer-that-holds-no-tokens.md`),
only website sessions and the CLI logins the user sets up
(`docs/adr/2026-10-29-the-cloud-computer-may-hold-the-users-command-line-logins.md`). The service
itself is `cloud_computer/`.

A Self-hosted Atlas runs the same machine in Docker on the user's own computer, with no AWS and no
broker: `uv run atlas cloud-computer docker` (`atlas/cloud_computer_docker.py`) builds
`conformance/`'s Debian image, makes a privileged container `atlas-cloud-computer` with its files on
the volume `atlas-cloud-computer-data` and its service published on `127.0.0.1:18790` only, runs
`provision.sh install` in it once (about five minutes, and again when this checkout's cloud computer
code changes), and on every run starts it if it is stopped, gives it a new key and, once it answers
with that key, points the profile's engine at it
(`docs/adr/2026-11-28-a-self-hosted-atlas-runs-its-cloud-computer-in-docker.md`). It comes back after a restart
(`--restart unless-stopped`). Proven 2026-11-28 on Linux x86-64; Docker Desktop on a Mac,
Apple silicon's Chromium and the coding agents' model relay are not yet. To try it on a Mac:
`infra/cloud-computer/try-on-a-mac.sh` (Docker Desktop running, the model's key in
`~/.atlas/keys.env`) drives the real app through each case and writes what it saw to `.verify/`.

```
server (user's profile) ──8790, the cloud computer's key──▶ cloud-computer serve   (user cc-browser)
                                                            ├─ /tunnel, a Mac's traffic, relayed by the server
                                                            ├─ the browsing proxy, on a loopback port: the Cloud route, or the Mac route while a tunnel is attached
                                                            ├─ each task's Chrome, on /data/tasks/<digest>/browser-profile, through that proxy,
                                                            │    loading /data/sign-ins and /data/password-managers, saving into ~/downloads/
                                                            └─ /run/cloud-computer-terminal/terminal.sock
                                                                 └─ cloud-computer terminal-runner (user cc-terminal)
                                                                      └─ each command, sandboxed: HOME=/data/home, starting in its task folder

/data/home  (~, every task's)          /data/trash       deleted files, 30 days
├─ chats/<chat title>/                 /data/sign-ins, /data/password-managers   the browser's logins
├─ routines/<routine name>/            /data/cli-logins   every command's CLI logins
├─ uploads/    files copied up         /data/tasks/<digest>/   one task's browser, display and state
├─ downloads/  what Chrome saves       /data/moving-in.json → /data/moved-in.json   the move-in, once
└─ earlier/    the old folders, moved in
```

| Piece | What it is |
|---|---|
| `provision.sh` | `install <cloud_computer project dir> [--server <address>]` on Debian 13 (the machine image): packages (system Python 3.13, ripgrep, glab and the rest from Debian, glab only where Debian packages it, 13 on, so a release still boots on the Debian 12 image; Node 24 LTS with npm from NodeSource's signed apt repository and gh from GitHub's, each repository's key taken only when its fingerprint is one `provision.sh` lists and fetched only when the keyring lacks one, and a release boot keeping the Node 24 and gh already installed when either maker's site doesn't answer), Chrome (Google Chrome on x86-64, Debian's Chromium elsewhere), the users, the data disk's folders, the server's address, the service in its own release folder with uv's Python 3.12 (`/opt/cloud-computer/current`), the proxy, the firewall and the units; a copy of this folder stays in `/opt/cloud-computer/infra` for the boot-time units. `update <project dir>` installs a release the server's release endpoint handed over; `data-disk` mounts the data disk at `/data`, formatting it the first time, and makes its folders. `set-key-hash <hex>` sets the SHA-256 of the key the user's profile sends. Every step is fatal; safe to run again |
| `take-release.sh` | As the machine boots, before the service: asks the server's release endpoint (`http://<server>:8791`) for this machine's key hash, Atlas's Web Bot Auth key while signing is on, and the server's release, and installs that release when it differs (`docs/adr/2026-10-10-a-cloud-computer-takes-its-release-from-the-server.md`). An endpoint that doesn't answer within a minute leaves the machine as it was |
| `tinyproxy.conf`, `allowed-domains`, `package-sources` | Default-deny HTTP/HTTPS proxy (`FilterDefaultDeny Yes`) permitting only domains in `allowed-domains`; private, loopback and metadata destinations stay blocked. `package-sources` is retained for compatibility |
| `cloud-computer.nft` | The terminal/proxy reach public destinations; private, loopback and metadata destinations are denied (a server the terminal runs may still answer the browser, replies only); Chrome reaches the open web but not instance metadata or private networks (DNS excepted), through the service's browsing proxy, which runs as the same user so the same rules hold and the terminal can't reach it; only the server reaches the service's port |
| `systemd/` | `cloud-computer-data.service` (the data disk, at boot), `cloud-computer-release.service` (`take-release.sh`, at boot), `cloud-computer-screen.service` (Xvnc: display `:1`, 1920x1200, on a 0600 socket only cc-browser opens, behind a fresh X cookie so no other user can draw on it or type into Chrome), `cloud-computer-desktop.service` (openbox on it), `cloud-computer.service` (the service, its Chrome on the screen) and `cloud-computer-terminal.service` (the terminal runner, starting in the home folder `/data/home` with `HOME` there, writable only in the folders its unit lists) |
| `desktop/` | Each task display's desktop: `tint2rc` (the dock: launchers only) and one `.desktop` launcher per app, each running `cloud-computer launch <app>`; `provision.sh` installs the original blue-wave wallpaper and installed Chrome/Chromium and Papirus native-app icons. Public GTK/Xfce defaults and the original Atlas Openbox decoration keep real windows readable. The default dock contains Chrome, Terminal, Files and Editor; native office apps remain available through explicit `OpenCloudComputerApp` requests and headless conversion. The shared `:1` screen gets the wallpaper only |
| `conformance/run.py` | Proves it from outside, as root: `run.py --key <key>`; some of its checks live beside it (`image_tools.py`: the terminal's tools and an npm install; `release_taken.py`: a booting machine takes the server's release, key and Web Bot Auth key) |
| `conformance/coding_job.py` | Proves a coding job with the OpenCode the image installs: a small job in a local test repository comes back with a commit on its Work branch, against a recorded model relay on a public-looking loopback address (no real key), every call carrying the job's token; with `--agent claude_code` (or all, the default) the user's Claude Code does the same job (`conformance/claude_code_job.py`): installed on first use from the release's lockfile, against a stub of Anthropic's Messages API, every call carrying the user's key, and a refused key failing a second job as `bad_key`; with `--agent codex` the user's Codex does (`conformance/codex_job.py`): installed on first use, against a stub of OpenAI's Responses API, no sign-in and a refused key each failing a job saying so, the user's key doing one that commits and is followed up on the same thread, a cancel leaving nothing running, and a login kept in Codex's folder with the command-line logins doing the next; `--device-sign-in` also checks the device sign-in shows OpenAI's link and code (a real request to OpenAI) |
| `conformance/mac_route.py` | Proves the Mac route behind the real firewall, with the service's own Python: an address-echo site on a public-looking loopback address sees the machine's own address with routing off, a stand-in Mac's (speaking the real tunnel frames from a second address) while it is attached and its own again once it goes, and a private address asked through the stand-in is refused and fails Chrome's navigation |
| `conformance/in-docker.sh` | A stand-in machine in Docker (Debian 13, systemd, privileged), provisioned from this checkout, then the suite; `KEEP=1` keeps the container for a look inside, `--system` runs everything except the coding script, and `--only <script> [its options]` runs one script. The cloud workflow runs system and coding conformance in parallel on separate stand-ins (`.github/workflows/cloud-computer.yml`) |

## Users and folders

| Path | Owner, mode | Holds |
|---|---|---|
| `/data/home` | cc-terminal:cc-shared, 2770 | The home folder, `~`, every task shares (`docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md`): `chats/<name>/` and `routines/<name>/` (each chat's and routine's task folder, where its relative paths and commands start), `uploads/` (files Atlas copies up for a chat), `downloads/` (what every task's Chrome saves) and `earlier/` (the old folders, moved in). The service's file routes and every command write there; the terminal's `HOME` |
| `/data/trash` | cc-browser, 0700 | What a task deleted, one entry per delete, outside the home folder so no task or command reaches it; emptied after 30 days (`cloud_computer/workspaces.py`) |
| `/data/tasks/<digest>` | made by the service in `/data/tasks` (cc-terminal:cc-shared, 2770) | One task's own state, named by the SHA-256 of its task id: its Chrome profile (`browser-profile/`, loaded from and saved back to the shared login stores), its display, control and lease records, and `folder`, the task folder it last named, for a request naming none (a screen ticket, the dock). Deleting the task removes it |
| `/data/browser-profile` | cc-browser, 0700 | The Chrome profile of a request that names no task |
| `/data/sign-ins` | cc-browser:cc-browser, 0700 (its files 0600) | Saved sign-ins: the cookies and local storage by site that every task's Chrome loads as it starts and writes back to, and the mark that older task profiles' sign-ins were carried in once; the service alone reads and writes it, and no command sees it (`docs/adr/2026-11-15-commands-never-read-the-saved-sign-ins.md`) |
| `/data/password-managers` | cc-browser:cc-browser, 0700 (its files 0600) | The user's password managers' own state (1Password's and Bitwarden's extension storage), one copy each that every task's Chrome loads as it starts, written back at Hand back and close, and the mark that the user connected one; the service alone reads and writes it (`docs/adr/2026-10-29-password-managers-are-signed-in-once-for-every-task.md`), and no command sees it, as the saved sign-ins |
| `/opt/cloud-computer/extensions` | cc-browser | The Chrome extensions `extensions.py` fetched, each unpacked only when its publisher's signature checks out and that key names its store ID: uBlock Origin Lite, I still don't care about cookies, 1Password and Bitwarden. The service loads them over Chrome's remote-control socket as Chrome starts (Google Chrome ignores `--load-extension`); a password manager only once the user connected it. `conformance/password_managers.py` proves both managers are there and load under their IDs |
| `/data/cli-logins` | cc-terminal:cc-terminal, 0700 | CLI logins: the config folders of `gh`, `glab` and `npm` (`cloud_computer/cli_logins.py` lists them), mounted read-write at `/cli-logins` in the sandbox of every command naming its task folder and of the native Terminal; a command naming no task folder must ask for the logins, and a repository transfer never gets them. Each tool's own variable names its config (`GH_CONFIG_DIR`, `GLAB_CONFIG_DIR`, `NPM_CONFIG_USERCONFIG`), with the programs a saved setting could name fixed by variables. Used only while it is cc-terminal's own and 0700, checked and bound by one descriptor (bwrap's `--bind-fd`) so a folder swapped in by name is never mounted. Chrome's user can't read it |
| `/data/moving-in.json`, `/data/moved-in.json` | cc-browser:cc-shared, 0640 | The move-in's plan while it runs, and its record once done (below): where each old task's work went, which the terminal reads too, and what the service couldn't read and so left in place (`left`) |
| `/data/work`, `/data/downloads`, `/data/tasks/<digest>/work` and `/downloads`, `/data/projects` | as provisioned | Legacy: the folders before the home folder. Made only for a request naming no task folder (an engine on an older release); a task that had them still reaches them as `work/` and `downloads/` until their files are moved into `~/earlier/` (and Project folders into the home folder), and there after. A new task's `work/` is just a folder in its task folder |
| `/data` (itself) | cc-browser, 0751 | The service's records: `challenges.json`, `linkedin-pages.json` |
| `/etc/cloud-computer/key.sha256` | root:cc-browser, 0640 | The key's hash; the key itself lives only in the user's profile |
| `/etc/cloud-computer/web-bot-auth.json` | root:cc-browser, 0640 | Atlas's Web Bot Auth signing key and the address of its key directory, while the server switches signing on: the service reads it as it starts, and Chrome then signs its page loads and API calls (`cloud_computer/web_bot_auth.py`, `docs/adr/2026-10-29-the-cloud-browser-signs-its-requests-with-atlass-key.md`). `take-release.sh` writes it from the release endpoint's answer, and removes it when the answer has none |

A chat's or routine's files live in its task folder in `/data/home`; the old per-task
`/data/tasks/<digest>/work` and `downloads` folders, the root `/data/work` and `/data/downloads`,
`/data/projects` and `/data/shared` are legacy, kept only for an engine on an older release.
The first time an engine on the home folder's release meets the machine it sends a move list
(`/home/move-in`, `cloud_computer/moving_in.py`): each task's old work goes into
`/data/home/earlier/<chat title>/` (its downloads into `downloads/` there), a task folder the list
doesn't name into `earlier/unnamed-<short id>/`, each Project folder (`/data/projects/<id>`) into
`/data/home/<project name>/`, and the root work, downloads and
`/data/shared` into `earlier/before-tasks/` (through the links provisioning left to the
size-capped disk, which stay). The plan is kept in `/data/moving-in.json` while it
runs and becomes the record `/data/moved-in.json`, so the move happens once and an interrupted
one finishes on the next list; the answer names the listed tasks whose folders moved, the only
ones whose `work/` the engine treats as moved. What a disk error left in place (`left`) is tried again beside the
service as it starts, at up to three starts in a row. `/data/shared` is no longer made.
Ordinary Stop leaves partial task files available; deleting a task removes its
`/data/tasks/<digest>` state, never its task folder in the home folder.

Root maintenance and the guard use separate temporary driver folders per OS user, so a fresh
pre-start cannot make the guard's defaults root-owned. The UID firewall permits only established
service-port replies to the configured server; it does not grant Chrome new private connections.

The terminal installs Python and npm packages in its task folder (a virtualenv, `npm install`);
it has no `apt`, which would need root, and root reads Chrome's profile.

Chrome receives allowlisted runtime variables rather than the service environment, preserving
its task display and time zone while excluding service credentials. Terminal helpers retain a
clean environment and their filesystem namespaces. Conformance seeds a synthetic private file
in Chrome's profile, and proves that the real runner allows ordinary work while refusing
absolute, relative and symlink reads of it; it proves no command, naming its task folder or not,
sees the saved sign-ins or the password managers' state. It also has one task's
command save a `gh` and a `glab` setting no variable overrides, reads them back from another task's, proves a command
that doesn't ask for the logins sees neither the folder nor its variables, and proves Chrome's
user can't list or read the CLI logins folder. Engine credential values never move to
this machine for redaction.

The machine's own clock stays UTC. The user's profile names the user's time zone on every request
(`Atlas-Rep-Timezone`), and commands and native apps start with it as `TZ`, read from <!-- allow-word: rep -->
the `tzdata` zone files `provision.sh` installs (the sandbox sees them under `/usr`). Chrome
starts with the zone of where its browsing comes out: the user's on the Mac route, and on the
Cloud route where the machine's own address is, which the service asks ipinfo.io and ipwho.is
once as it starts; the user's while nobody could say. A Chrome on another route's clock starts
again when its task's next run begins
(`docs/adr/2026-11-09-the-cloud-browser-keeps-the-clock-of-where-it-browses-from.md`).
`conformance/browsing.py` checks the looked-up zone, or the user's where no lookup service
answers the machine.

## Booting

Each release installs Atlas's coding agent beside the service: `npm ci` in its `coding_agent/` folder, OpenCode (MIT) at the version and checksums that lockfile pins, about 210 MB, run for each coding job (`cloud_computer/cloud_computer/opencode.py`), with the coding skills in that folder's `skills/`; `conformance/coding_job.py` checks it, and that its session lists the skills and loads one.

The user's Claude Code (Anthropic's, proprietary: "© Anthropic PBC. All rights reserved", used under Anthropic's terms) is in no image and no release install. The release carries only its lockfile, `claude_code/package-lock.json` (the Claude Code version it pins, each platform package's checksum, read from it by the service and never repeated in code). The first coding job of a user who picks it installs it, about 340 MB, with `npm ci` into `~/.local/share/atlas-claude-code/<version>` in their home folder, as a command of the job's task in its sandbox, and every later job checks the installed lockfile against the release's. It runs with the user's own Claude API key from their secrets and calls Anthropic directly (`cloud_computer/cloud_computer/claude_code.py`). It is not listed in `THIRD_PARTY_NOTICES.md`, since Atlas doesn't bundle it.

The user's Codex (OpenAI's, Apache-2.0) is installed the same way, though its licence would let the image carry it: it is about 412 MB that most users never run. The release carries its lockfile, `codex/package-lock.json` (the Codex version it pins, each platform package's checksum); the first Codex job, or the first device sign-in, installs it into `~/.local/share/atlas-codex/<version>`. Its own state, the user's sign-in among it, is `~/.local/share/atlas-codex/home` (`CODEX_HOME`), in the home folder's `.local`, which is kept with the command-line logins, so the user signs in there once (`codex login --device-auth`: OpenAI's link and a one-time code, opened on any device) for every later job; an OpenAI API key among the user's secrets signs it in for that job alone, never written, when there is no sign-in. Each job of either runs as one live session (Claude Code's stream-json input mode, Codex's app server) that takes steers, interrupts and images (`docs/guides/cloud-computer/coding-jobs.md`). It calls OpenAI directly (`cloud_computer/cloud_computer/codex.py`). Like Claude Code it is not listed in `THIRD_PARTY_NOTICES.md`, since no release bundles it.

A new version of any of the three arrives as Renovate's weekly update PR (`renovate.json`), which changes only these lockfiles and merges once the coding job conformance, the desktop's coding job tests and one real coding job pass (`docs/adr/2026-11-12-coding-agents-stay-current-through-a-weekly-checked-update.md`). After the merge, a cloud computer takes the new OpenCode with the next server release, at its next boot: `take-release.sh` installs that release and its `npm ci` installs the new version; a job already running keeps the old program until its server stops, and the last three releases are kept. The user's Claude Code and Codex install the new version at their next job, which finds the installed lockfile differs from the release's. A nightly run (`.github/workflows/opencode-next.yml`) tries OpenCode's `dev` build with `in-docker.sh --only coding_job.py --agent atlas` and opens an issue when it breaks.

Each release installs browser_run_code's worker beside the service: `npm ci` in its `run_code/` folder, `playwright-core` from that lockfile, on the machine's Node 24 (`docs/adr/2026-11-02-browser-scripts-run-through-an-allow-list.md`). The conformance check `a_browser_script_runs_through_its_allow_list_on_node_24` runs a script on example.com and an attempt to reach the process, which must fail.

Package installation waits up to 120 seconds for the system package-manager lock, so an
unattended upgrade does not immediately abort a required release. An exhausted wait
still fails installation; no lock file is deleted and no package-manager process is killed.
On a disposable conformance guest with the service and terminal runner stopped, run
`python3 conformance/chrome_update.py --provision ./provision.sh --source /opt/cloud-computer/current`
checks replacement of an obsolete test Chrome package by the official stable candidate, twice,
with retained synthetic profile bytes. Run only on a stopped disposable x86_64 conformance guest:
it deliberately replaces its Chrome package. `update` refreshes the official repository and
Chrome on every release installation; an already-installed binary does not skip the refresh.
The next browser launch uses the updated version. It does not clear browser profiles.

`python3 conformance/package_lock.py --provision ./provision.sh --source /opt/cloud-computer/current`
from this folder. It holds the real frontend lock, requires the public update command to wait,
then releases the lock and requires the update to succeed. It performs a complete release
update and requires `/etc/cloud-computer/conformance`; never run it on a user's computer.

The installed service sizes how many task displays Chrome keeps at once from the machine's
memory (`--browser-limit auto`): one per 1.5 GiB once 1 GiB is kept for the rest, from two to
eight, so two on the initial 4 GB machine and more on a larger one
(`docs/adr/2026-10-21-browser-capacity-follows-the-machines-memory.md`). The existing display
queue handles additional active tasks, and inactive displays can be reopened from their saved
profiles. Four retained browsers on the CRM acceptance machine exhausted memory and caused
navigation failures. A number still sets it outright; the standalone CLI/library default
remains four.

A machine sleeps after its configurable idle grace, initially five minutes, and is woken by
the machine broker on the server (`atlas.machines`, `infra/server/README.md`). The broker checks
once a minute. Active computer work keeps it awake; passive Screen viewing and waiting for a
user do not keep it awake indefinitely. API-only work runs on the engine without waking it.
Idle sleep rechecks activity and persists a reversible admission hold. Ordinary stop saves and
closes browsers; accepted hibernation images retain processes behind a kernel fence. Newly admitted work cancels preparation; later HTTP requests receive an explicit
pre-dispatch sleep refusal, and Screen/dock input is blocked. The broker coordinates wake/stop
and releases the hold after recovery, preserving Tasks and private Take over holds. A service
restart cannot silently release admission. Unanswered preparation never authorizes an idle stop.
Stopping keeps the persistent data disk; task deletion removes that task's data, and profile
deletion removes the machine and its disks. Each boot runs, in order:

1. `cloud-computer-data`: the data disk (the volume that isn't the system disk) at `/data`,
   formatted the first time, then its folders. A rebuild replaces only the system disk, so the
   user's sign-ins and files stay. Existing bounded storage mounts before folder permissions are
   updated, because the profile links point into that filesystem. With no second disk (Docker),
   `/data` stays on the system disk. A failed data mount prevents release/service startup.
2. `cloud-computer-release`: the key's hash, the Web Bot Auth key while signing is on, and the server's release, from the server's release endpoint.
3. The screen, its desktop, the terminal runner and the service, which answers the broker's
   `GET /activity` (its release, and how long nothing has used it) once it is up.

## Building the machine image

By hand, once per change to this folder's system pieces (packages, Chrome, units), with an admin
on the AWS account (the spec's last ticket). The service itself comes from the server at each boot.

1. Launch a builder: Debian 13 x86-64 (`/aws/service/debian/release/13/latest/amd64`), t3.medium,
   in the cloud computers' subnet, with an encrypted 24 GB system disk.
2. Copy a release's `cloud_computer/` and `infra/cloud-computer/` onto it and run
   `sudo infra/cloud-computer/provision.sh install cloud_computer --server <server private IP>`.
3. On this disposable builder only, stop the service, runner and displays; unmount /data/projects,
   then clear builder data without following links or crossing mounts. Include hidden backing
   storage and the capacity marker. Never use the old /data/* recipe on a mounted Project disk
   or user machine. Empty the key hash and disable cloud-init before imaging. The installed
   firewall admits only the server on 8790, so SSH ends with the install: stop the builder and
   do this step on its system disk attached to a helper machine (nothing runs on it there).
   Debian's cloud-init pins the network to the builder's MAC address and nothing rewrites it once
   cloud-init is off, so replace it with DHCP matched by interface name (`en*`), as
   `prepare-hibernation-image.sh` does; empty `/etc/machine-id` and remove the build's SSH key.
   Then move the disk back. (Built this way on Debian 12 2026-10-24: `ami-0example00000000`.
   No Debian 13 image has been built yet; a developer builds it with these steps.)

4. Stop the builder, `aws ec2 create-image`, and put the image's id in the server's
   `/etc/atlas/machines.json` (`image_id`). Terminate the builder.

## Expanded baseline

Provision/update install Git, gh, ripgrep, Node 24 with npm, LibreOffice, FFmpeg, Thunar, Xfce Terminal and private accessibility support,
with public egress guarded at destination UIDs. A fixed /data/.project-storage/volume.img bounds
Projects and private Task/environment/browser data. /data/project-capacity records its size;
default10GiB, initial host reserve1GiB. Test provisioning may set --project-bytes. Server policy
must match the physical size. No live resize/shrink helper exists.

Migration preserves owners and backups. Interrupted migration/capacity mismatch needs offline
inspection. Stop/rebuild preserve disk state; unsaved app RAM is lost. Changed-release upgrades
run before work at boot. See docs/specs/2026-10-11-atlas-cloud-capabilities.md.

Conformance uses a Debian 13 systemd container on Ubuntu 22.04. Ubuntu 24.04's host AppArmor
policy can refuse bubblewrap UID maps even inside a privileged Debian container. The CI runner
uses the earlier supported host rather than disabling the sandbox or changing global host policy.

Common skill helpers use `/opt/cloud-computer/document-runtime/bin/python`, prepared at install
and update with ReportLab, python-docx, openpyxl, python-pptx, pypdf and Pillow. The runtime is
read-only for task users; custom Python requirements use isolated task venvs.
The default task `python3` also includes distro-maintained NumPy, pandas, Matplotlib and Pillow,
installed at both image creation and release update. Data cleaning and headless PNG charts do
not require a task-time install. `conformance/data_analysis.py` exercises these imports and a
synthetic clean/group/chart workflow through the terminal sandbox, without network downloads.
`conformance/office_copy.py` builds a real deck with the document runtime and turns it into a PDF
with the command the engine sends for a published Office file's PDF copy.

Teach a task recordings (ffmpeg's x11grab of the task's display, 15 fps, H.264, silent, at most
ten minutes) are private under `/data/demonstrations/<identity-digest>/` (mode 0700) while they
record. Stop recording publishes `demo.mp4` with `session.json` (times and the browser's page log)
to the home folder's `teach-sessions/teach-<UTC>-<uuid>/`, where Atlas learns from it and then
deletes it; Discard recording and task deletion delete it, published or not, leaving a
non-sensitive lifecycle marker. Graphical conformance verifies real 15 fps H.264 capture, the
page log, publishing, automation exclusion, private directory modes and deletion.


## EC2 hibernation images and recovery (retired)

Retired by `docs/adr/2026-10-29-fast-wake-is-a-firecracker-trial-not-ec2-hibernation.md`: the
Ubuntu 22.04 hibernation image is no longer built, `prepare-hibernation-image.sh` and
`verify-hibernation.sh` are not part of any image step, and `hibernate` stays `false`. Machines
use ordinary stop and start on Debian 13. The code and its conformance stay in the tree; this
section describes them as they were.

The implementation is opt-in per machine; a legacy record continues ordinary stop/start even
when the launch configuration enables hibernation. See
`docs/adr/2026-10-16-ec2-cloud-computers-preserve-running-state-during-idle-sleep.md`. AWS acceptance is a separate rollout gate.

Build only on a fresh Canonical Ubuntu 22.04 x86-64 EC2 builder using a supported HVM/EBS AMI
(22.04.2 serial 20230303 or newer). Record the exact parent AMI, Canonical owner, Region,
architecture, instance type, package versions, kernel, release commit and KMS key in the image
manifest. Run `prepare-hibernation-image.sh` BEFORE `provision.sh install`; it installs the AWS
kernel/agent, enables cgroup v2 requirements and disables KASLR. Pin the resulting accepted AMI,
not a moving latest-image lookup, in the server configuration.

On a fresh Canonical builder, complete the operator's public-key bootstrap first, then disable
cloud-init and instance metadata before installing Atlas or rebooting for image preparation.
The preparation script disables cloud-init and replaces Canonical's builder-MAC-specific
netplan with DHCP matched by interface name, so a cloned ENI works without metadata. The builder
has no instance role. Otherwise cloud-init can treat disabled metadata as a new datasource and
regenerate host keys. Keep build sources outside `/tmp`, which boot may clear.

The upstream AWS hibinit agent honors `/var/lib/hibinit-agent/hibernation-enabled` without IMDS.
The builder seeds that semaphore; the adapter only launches hibernation with AWS's launch-time
option. This preserves disabled metadata and no instance role. Validate the installed agent's
semaphore layout; an unsupported layout fails the build. Verify agent initialization, `/swap-hibinit`
capacity and `/sys/power/state` after the builder reboots. Do not enable metadata to work around
a failed image. See [AWS prerequisites](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/hibernating-prerequisites.html)
and the [AWS agent](https://github.com/aws/amazon-ec2-hibinit-agent).

The root volume must fit the configured OS/app budget, all instance RAM, and at least 1 GiB
extra. For the initial 4 GiB instance and 24 GiB work budget use an encrypted 32 GiB root.
The separate encrypted `/dev/sdf` data disk is retained across stop/start. Image only an empty
root: exclude builder data-volume mappings, clear synthetic `/data` contents and key hash,
remove `/var/lib/cloud-computer-control` state and the disposable conformance marker, and follow
the existing image-cleaning procedure. Never image a user computer or real sign-ins. Tag the
accepted AMI `atlas:hibernation-image=ubuntu-22.04` only after local image checks; the production
migration gate additionally requires the designated AWS acceptance report.

`/opt/cloud-computer/hibernation` is a public, root-owned capability marker. It contains no
secret and must be readable by the terminal user. The private `/etc/cloud-computer` directory
keeps its existing permissions. The control service owns machine-specific cgroups outside the
guard's unit. A launcher registers each Chrome/display/native process before executing it;
pending native launches remain active until registration completes. Descendants inherit the
same cgroup. The guard remains responsive while all untrusted workload cgroups are frozen.
Browser and terminal children occupy separate subgroups within each task. A terminal-only
restart drains every terminal subgroup before publishing a new Project writer generation.
Before a fresh guard starts, root kills orphaned workloads behind a persisted cold-recovery
hold; a new process registry never thaws processes it no longer manages. Ordinary idle sleep
mode on a migrated image retains these restart fences.
Only root or the guard's service cgroup can freeze, kill or thaw; execution users can register
their own launching process but cannot release the fence. The task sandbox mounts no control
socket or writable cgroup filesystem.

The broker negotiates `mode=hibernate` plus a durable operation ID. Preparation closes HTTP,
Screen and dock admission, checkpoints safe addresses, freezes workloads and invalidates
screenshots, parked receipts and Screen tickets. Commands, terminals, capture and teaching keep
the machine awake. Editor/Office sessions require a quiet process-tree CPU/disk interval;
unknown or runnable processes stay busy. File-manager transfers and terminals remain awake.
Quiet supported GUI apps can hibernate; ordinary shutdown still waits for
those apps to close. Existing Screen connections close at the hold and reconnect with new tickets.

On wake, `resume-release.sh` checks the required server release as root while workloads stay
frozen. A system-sleep hook starts it and a timer retries failures. Its release marker includes
the kernel suspend offset, so a pre-sleep check cannot authorize a later wake even if the hook
was missed. `verify-hibernation.sh` enforces local kernel/agent/image compatibility before the
service starts or a required release is installed. Required release changes kill old workload
cgroups and restart the guard/runner; an OS-required reboot also takes cold recovery. Those
paths preserve saved files and profiles, and explicitly report possible unsaved-memory loss.
No installer endpoint, Profile-held AWS authority or guest instance role is added.

The image configures chrony against AWS Time Sync. Production recovery requires clock
synchronization before lease checks and command-deadline expiry. Retained editor/Office apps
keep their existing awake-runtime limit; ordinary shell wall deadlines still expire before thaw.
The resume check brings sources online, arms a bounded step and requests a fresh burst before
waiting for verified synchronization. It does not wait for the normal polling interval to
discover a source again. Failed checks retry after five seconds with one-second timer accuracy;
systemd's default minute-wide timer coalescing must not add a minute to recovery. The root CLI
conformance test uses an external clock-command fixture for fresh/unreachable sources; real
AWS time and resume latency still require live acceptance.
Root persists at most five
release/check attempts per operation per kernel boot; exhaustion reports recovery failure while keeping the
hold. After repairing the dependency, root can run
`/opt/cloud-computer/infra/resume-release.sh --retry` to explicitly reset that budget. A
successful verified check is not repeated merely because engine reconciliation is still pending.
Hibernation preserves the kernel boot ID and its exhausted budget. An ordinary cold boot gets
one fresh bounded budget, including for a journal written before boot IDs were recorded; it
still checks the required release and clock and reconciles task authority before thawing.

`/machine/resume` remains held while updates are unchecked. It distinguishes memory restoration,
a cancelled preparation and cold/service restart using operation, boot/service identity and the
kernel suspend offset. Atlas reads current Tasks/Project selections from the Profile database
and reconciles the exact retained inventory before root thaws it. Stops/deletions delivered
while held revoke leases immediately; stale reconciliation cannot restore that authority.
Private Take over remains until explicit Hand back. New observations and task claims are
required; unknown command or external-action outcomes are never replayed.

A missing release source, invalid recovery identity, failed freeze, failed update or uncertain
stop stays held. The client stops waiting after ten minutes with an actionable failure; an
operator can repair the dependency and retry. Root `machine-data ordinary <profile>` drains and
switches that machine to ordinary stop/start. It does not erase saved data or promise to recover
unsaved RAM. The broker retries an unresolved stop and falls back to ordinary stop after two
minutes while retaining the recovery identity and billing uncertainty.

`conformance/in-docker.sh` checks the existing Linux behavior then the actual cgroup fence;
`--use-built-image` permits an already-built disposable Debian 13 image when the registry is
unavailable. The hibernation check requires `/etc/cloud-computer/conformance` and synthetic data;
it cannot prove EC2 suspend-to-disk, KMS or EBS restoration. Do not run it on a user machine.
It also verifies a cold bounded-data remount, retained unsaved editor text, current-authority
cold restore with different source UIDs/GIDs (a link a command left in the CLI logins neither
stopping it nor followed), deleted-task fencing, bounded retry failure and
both executor-crash drains. Desired numeric owners are journaled before restore mutations, so
an interrupted conversion cannot apply an overlapping UID mapping twice.

The startup regression gives root pre-start and the guard a fresh shared temporary root. The
network regression uses a private network-namespace client against the real authenticated HTTP
service, verifies replies and invalid-key refusal, and confirms new browser private connections
stay blocked. It restores the original firewall and removes its links before returning.

Native desktop appearance follows `docs/adr/2026-10-17-native-desktop-appearance-is-provisioned.md`.
`conformance/native_desktop.py` launches real Thunar/Mousepad through the installed service and checks
that Xfce Terminal still refuses automated observation and root screenshots. The original
wallpaper is `desktop/wallpaper-source.png`, generated with the built-in image-generation tool
for Atlas; provision/update derive the 1920×1200 display asset without runtime downloads.
