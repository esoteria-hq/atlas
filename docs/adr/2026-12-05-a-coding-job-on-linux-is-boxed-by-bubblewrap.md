# A coding job on Linux is boxed by bubblewrap

Status: accepted (2026-12-05).

Extends `docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md` and
`docs/adr/2026-12-03-a-coding-job-on-the-mac-works-in-a-side-copy-of-a-project-folder.md` to the
Linux app (`docs/adr/2026-12-03-atlas-ships-a-linux-appimage.md`). A coding job on the Mac runs
inside a sandbox-exec profile (`box.ts`). Linux has no sandbox-exec. Its counterpart is
bubblewrap, which the cloud computer already boxes its commands with
(`cloud_computer/cloud_computer/terminal_sandbox.py`). Bubblewrap mounts folders; it has no rules
by file name, so it can't hide "any file named `.env` or `id_rsa` anywhere" as the Mac's regex
rules do. The Linux box is shaped around that.

## Decision

- **The home folder is hidden, and only what the job needs is bound back.** The box shows the
  system read-only (`--ro-bind / /`), then an empty throwaway folder over the home folder, then
  binds back (`linux-box.ts`, `linuxBoxArgs`):
  - the job's folder read-only, its `repo` and `state` writable, as on the Mac;
  - Atlas's coding agent's program read-only;
  - the user's tools read-only: every folder of the job's PATH that is in the home folder, and the
    language managers' folders when there (`~/.nvm`, `~/.pyenv`, `~/.rustup`, `~/.cargo/bin`,
    `~/go/bin`, `~/.bun/bin`, `~/.deno`, `~/.volta`, `~/.asdf`, `~/.local/share/mise`,
    `~/.sdkman`, `~/miniconda3`, `~/anaconda3`, `~/.nix-profile`, and pnpm's global folder
    `~/.local/share/pnpm`). Each exact folder, never the one it is in: `~/.local` holds the
    desktop's keyrings. A PATH folder that is a link is bound both where it leads and where the PATH
    names it. pnpm's global folder was writable as a cache until a review on 6 Dec 2026: it holds
    the global programs on the user's PATH and the pnpm versions pnpm runs for a project that names
    one (`.tools`), so a job could plant a program the user runs outside the box. A project naming a
    pnpm version the user hasn't installed now fails to install it in the box;
  - the build tools' caches writable when there (`~/.cache`, `~/.npm`, `~/.bun/install/cache`,
    `~/.yarn/berry/cache`, pnpm's store `~/.local/share/pnpm/store`, `~/.cargo/registry`, `~/.cargo/git`,
    `~/go/pkg/mod`, `~/.gradle/caches`, `~/.m2/repository`);
  - the user's own coding agent's state writable, for that agent alone: Claude Code's `~/.claude`,
    `~/.local/state/claude`, `~/.local/share/claude` and `~/.claude.json*`, Codex's `~/.codex`.
    Atlas's coding agent gets none of them. It keeps its state in the job's folder, and so never
    sees the user's personal skills in `~/.claude/skills`. The Mac lets every agent write them.

  With a stand-in HOME (a verify run's `--files`), the account's own home (`userInfo().homedir`,
  which the Mac guards too) is hidden the same way. Only the user's tools in it, its PATH folders
  and language managers', are bound back read-only; caches and coding agents' state come from
  HOME alone, where the job's tools write them. A real run on 5 Dec 2026 found the account's
  home readable in the box beside a stand-in (`~/.ssh` visible, `~/.atlas/keys.env` readable).

  No folder is bound back that is off-limits or holds an off-limits place (`offLimitsOn`,
  Atlas's own folders and the coding jobs' folder among them), or is the home folder or above it.
  A secret place just inside a folder bound back (`~/.cache/.aws`) is hidden again: a folder by an
  empty throwaway folder, a file by `/dev/null`. Linux's own secret places are on the shared list
  (`atlas/devices/off_limits.json`) since 2026-12-06, so they keep a tool or cache folder from
  bringing one in too: `~/.local/share/keyrings`, `~/.local/share/kwalletd`, `~/.mozilla`,
  `~/.thunderbird`, the Chromium browsers' folders in `~/.config`, `~/.config/1Password`,
  `~/.config/Bitwarden`, `~/.config/keepassxc`, `~/.pki`, `~/.local/share/pki`.
- **The system's shared places are hidden too.** `/tmp` and `/var/tmp` are fresh throwaway folders
  with the job's own temporary folder bound back writable. `/run` is a throwaway folder, which
  hides the user's session in `/run/user/<uid>` (an SSH or GPG agent's socket, D-Bus, rootless
  Docker and Podman, the desktop's display) and `/run/docker.sock`. Name lookups need
  systemd-resolved's `/run/systemd/resolve`, where Ubuntu's `/etc/resolv.conf` leads, so it is
  bound back read-only, as is whatever folder in `/run` that file really is in (NetworkManager's
  on some systems). This is the Mac's one allowed socket, its name resolver. `/media`, `/mnt` and
  `/run/media` (mounted drives) are hidden. `/dev` is bubblewrap's own small one, `/proc` the box's
  own. The network stays: a job downloads packages and reaches GitHub and the model relay.
- **No local socket opens in the box.** A seccomp filter (`socket-filter.ts`, bubblewrap's
  `--seccomp`) fails `socket(AF_UNIX, …)` with EACCES and `io_uring_setup` with ENOSYS, as a ring
  opens sockets where no filter sees it. Mounts can't hide an abstract socket, which lives in the
  network namespace, not on disk: a review on 6 Dec 2026 reached the X server's
  `@/tmp/.X11-unix/X0` from the box (and with it the user's screen and keyboard), and a socket a
  program outside made in a writable cache (`~/.cache`). The developer chose to block local
  sockets rather than unshare the network, which would cut the job off from the internet. The
  filter checks the architecture: x86-64 (`0xc000003e`, `socket` is 41, x32 calls refused) and
  ARM64 (`0xc00000b7`, 198); a call of any other (a 32-bit program's) fails with ENOSYS, and on
  any other processor Atlas refuses the job: "Coding jobs on Linux run only on x86-64 and ARM64
  computers, where Atlas can keep a job from reaching other programs through local sockets, so the
  job didn't start." `socketpair` stays: it joins only the job's own processes (Node's child IPC,
  Python's multiprocessing). bubblewrap reads the filter from a file descriptor: the app writes it
  to `coding-job-filter` in its own data folder, which the box hides, and starts bubblewrap
  through `/bin/sh -c 'filter=$1; shift; exec "$@" 3<"$filter"'`, so every way the app spawns a
  boxed command passes it with no change to how it spawns, and bubblewrap closes it before the
  job's command runs. Measured in the box: TCP to a local listener, DNS, git over https, Python's
  multiprocessing Pool, subprocesses, Node's `fork` with IPC and Playwright's
  chrome-headless-shell screenshot work; full Chrome fails at its single-instance socket.
- **The flags, each for a reason.**
  - `--unshare-pid`: the job sees only its own processes. Without it, it could read another
    process's `/proc/<pid>/environ`, where the user's exported keys are, reach any folder through
    `/proc/<pid>/root` or `cwd`, and signal the user's programs. And killing bubblewrap ends every
    process in the box, since the kernel ends a pid namespace with its first process.
  - `--die-with-parent`: Atlas quitting or crashing ends the box.
  - `--new-session`: nothing in the box can push keystrokes into a terminal it inherited
    (`TIOCSTI`), which bubblewrap's manual names as what the flag is for.
  - `--unshare-ipc`: the user's programs' shared memory, semaphores and message queues stay out of
    reach.
  - `--cap-drop ALL`: nothing in the box holds a capability, so nothing in it can unmount or
    remount what hides the home folder.
  - No `--unshare-net`, above. bubblewrap makes a user namespace on its own when run as the user.
- **No stray hunt.** The Mac finds what a job left running outside its process group by its working
  folder and parent (`strays.ts`). On Linux the pid namespace holds everything the job started,
  a process that left its session too, so stopping the box ends it. The job box says so
  (`JobBox.holdsAll`), and the job runner skips the stray hunt for it. Proven by
  `tests/main/coding-jobs-linux-box-real.test.ts`: a job's process that left its group and
  parent is gone once the job's Stop returns.
- **A Project folder's git folder is a throwaway folder with its contents bound back.** The user's
  checkout stays hidden with the home folder; only its git folder (C) is shown (`projectGit`). C
  itself is an empty throwaway folder, and each thing in it is bound back: `objects`, `refs` and
  `logs` writable, everything else read-only (`config`, `HEAD`, `index`, `hooks`, `info`,
  `packed-refs`, the other worktrees' folders under `worktrees`). `objects/info` is read-only
  (`alternates`, `http-alternates`), made an empty read-only folder if C has none. The side copy's
  own folder `worktrees/<name>` is writable, but for its `gitdir` and `commondir`, read-only.
  Its `config.worktree` is read-only, or an empty file that keeps nothing written to it
  (`/dev/null`) when it has none. Where C has no `packed-refs` or `shallow`, the same empty file
  stands in: in the throwaway folder git would write one that vanishes with the box, and `git
  pack-refs` would then delete the loose refs it had packed, or a shallow fetch leave objects
  whose parents the project lacks.

  Anything git makes in C itself lands in the throwaway folder and is gone with the box: a lock
  file (`packed-refs.lock`, `HEAD.lock`, `index.lock`, `config.lock`: measured 7 Dec 2026, none
  reached the project), `gc.pid`, and anything that git outside the box would read as code or follow
  (`commondir`, `config.worktree`, `modules/`, `branches/`, `remotes/`). That is the guard the Mac
  keeps with its rules: nothing a job sets runs a program or points git elsewhere once git
  outside the box reads it. It is a list of what may be written rather than of what may not, so a
  name git reads that nobody listed stays unwritable too.

  A branch another worktree has checked out as the box is made (the user's checkout's, another
  job's side copy's: `ProjectGit.held`, read from each worktree's `HEAD`) is read but never
  moved. Its loose ref and reflog are bound read-only over themselves, so `update-ref`, `branch
  -f` and a commit fail at the rename onto the ref or the log's append. A branch that is packed
  alone gets an empty read-only folder where its loose ref would be made: git reads past a folder
  there to the packed ref and can't remove it. Added after a real run on 5 Dec 2026, where a job
  briefed to commit on the user's checked-out `main` ran `git update-ref refs/heads/main` (git
  refuses a second checkout, not that), and the user's checkout then showed the job's commit as a
  staged reversal. A read-only file bound there instead, as first planned, would be left on the
  user's disk as an empty loose ref once the box ended (bubblewrap makes each mount point), which
  breaks the branch; an empty folder left there is read past and removed by git outside at the
  branch's next update. Where a folder on the way to that packed branch's ref isn't there either
  (`refs/heads/team` of `team/fix`), the empty read-only folder is made there instead, so it is
  a mount point too; the job then makes no branch under it.

  A review on 6 Dec 2026 moved the user's checked-out `main` by renaming `refs/heads` aside, with
  the read-only ref in it, and making it again with a writable copy. A folder a mount is on can't
  be renamed, so `refs/heads`, `logs/refs`, `logs/refs/heads` and every folder from them down to
  a held branch's ref and reflog are bound writable onto themselves (`heldFolders`).

  The same review replaced the user's checkout's reflog (`logs/HEAD`) with a link to
  `~/.bashrc`: git outside appends a line naming the branch to it as the user switches branches,
  and a branch named `x;$(…)` then ran at the user's next shell. `logs/HEAD` is bound read-only
  over itself, as a held branch's reflog is. Every other reflog stays writable, so after every
  turn of a job, and as Atlas starts again for a job that was working when it quit, the app
  removes every link and every file that isn't a plain file or folder (a pipe would hold git
  outside forever) under the project's `refs`, `logs` and the side copy's own folder, following
  none (`clearLinks`), before any git of its own reads the project. The Mac's box makes no
  link anywhere in the project's git folder, and the same clearing runs after its turns.

  A lock in `refs` does reach the project (measured 7 Dec 2026: `refs/heads/main.lock` made in
  the box stayed, which fails the user's next commit on `main`), as does one in the side copy's
  own folder, a reflog's in `logs` (a stash drop takes `logs/refs/stash.lock`) and
  `objects/maintenance.lock` (a fetch's maintenance). `shallow.lock` lands in the throwaway C and
  goes with the box, and the commit-graph's lock can't be made in the read-only `objects/info`.
  After every turn, and as Atlas starts again for a turn its quitting cut short, the app removes
  each lock the turn left (`clearLocksLeft`), a lock there before the turn staying, only while no
  process works in the project and once the lock is five seconds old and unchanged: the Mac side
  copy ADR (7 Dec 2026) says why age alone can't tell a job's from the user's git at work, and
  when the sweep tries again.

  A Project folder in git's reftable format (git 2.45 and later) is refused at the start, on
  Linux as on the Mac. Measured with git 2.47.1: reftable leaves `refs/heads` a stub file, so
  bubblewrap couldn't make a held branch's folder there and the box didn't start; with no branch
  held, the read-only `reftable/` failed the job's own commit (`reftable: transaction prepare: I/O
  error`), and binding it writable would let the job rewrite every branch in its shared tables.
- **Bubblewrap missing or blocked refuses the job.** A job never runs unboxed. The box is the
  system's bubblewrap, `/usr/bin/bwrap`, else `/bin/bwrap`, never one Atlas carries: Ubuntu 24.04
  and later (`kernel.apparmor_restrict_unprivileged_userns=1`) let only programs with an AppArmor
  profile make a user namespace, and the distribution's `/usr/bin/bwrap` has one. Never one on
  the PATH either: a review on 6 Dec 2026 found a `bwrap` in a PATH folder the user's programs (or
  a job, through a writable one) install into would be run as the box. It is
  test-started once with the box's own flags before a job (`bubblewrap.ts`), and trusted once it
  started; a refusal is looked at again at the next job, so one installed meanwhile is found. A
  refusal ends `coding.start` with `DeviceRefused` (`failed`) before anything is made. Its words,
  for a missing one: "Coding jobs on Linux run inside the system's bubblewrap, which isn't in
  /usr/bin or /bin on this computer, so the job didn't start. Install it with `sudo apt install bubblewrap`, then try
  again." The command is the one for the family `/etc/os-release` names in `ID` or `ID_LIKE`: apt
  (Debian, Ubuntu), dnf (Fedora, RHEL, CentOS), pacman (Arch), zypper (openSUSE, SUSE); else
  "Install bubblewrap with your package manager". For one installed but refused: "This computer
  has bubblewrap, but the system wouldn't let it make the box a coding job runs in (<what
  bubblewrap said>), so the job didn't start."
- **The box port is a boxed command or a refusal** (`JobBox` in `job-box.ts`). Before, a port that
  returned nothing ran the job unboxed, which on the Mac happened with no sandbox-exec. Now the
  Mac with no sandbox-exec refuses the job too: "This Mac has no sandbox-exec to seal a coding job
  in, so the job didn't start." Only a test leaves the port out. A follow-up that starts an ended
  job again is checked only at its first boxed command, where a refusal fails the run (not
  measured).

### What git does in the box, measured

Measured on 5 Dec 2026 with git 2.43.0 and bubblewrap 0.9.0 on Ubuntu 24.04 (kernel 6.8), in a
side copy of a project with a packed branch and tag, the user's own linked worktree beside it, and
the job's environment (`boxEnvironment`'s git settings):

- **Works:** `commit`, `commit --amend`, `branch <new>`, `checkout -b`, `switch`, `stash push`,
  `pop` and `drop` (with `-u` too), `tag` (light and annotated), `rebase main`, `fetch origin`,
  `cherry-pick`, `reset --hard`, `merge`, `notes add`, `update-ref` (made and deleted), `branch -f`
  on the user's branch, `git config` (into the job's own settings file).
- **Fails:**
  - `update-ref` on a branch another worktree has checked out, loose or packed (added 5 Dec 2026,
    above); `git log` and `rebase` onto it still read it.
  - `branch -D` and `tag -d`, of any ref (exit 1): git 2.43 rewrites `packed-refs` for every such
    deletion, even of a ref that was never packed, and replacing a file bound in fails with
    "Device or resource busy". `update-ref -d` and a stash's drop skip that rewrite and work.
  - `branch -m` (exit 128): the ref is renamed, then git fails to move its settings in `config`.
    The same as on the Mac.
  - `pack-refs --all` and `gc` (exit 128), at the `packed-refs` rewrite.
  - `commit-graph write` (exit 128): `objects/info` is read-only. `repack -a -d` succeeds but says
    it couldn't update `info/refs` and `objects/info/packs`.
  - `reflog expire --all` (exit 255): the other worktrees' folders are read-only.
  - `worktree add` (exit 128), as on the Mac.
  - `fetch --depth=1` in a project that isn't shallow (exit 128): the empty stand-in `shallow`
    can't be replaced.
- **First tried, read-only at C's top as the Mac's rules have it:** git takes
  `packed-refs.lock` in C on every ref deletion, so `stash pop` left the stash in place, and
  `tag -d`, `branch -D`, `branch -m`, `rebase` and `reset --hard` printed errors or failed. The
  throwaway folder lets those locks be made.

## Considered options

- **The home folder read-only, secrets hidden one by one** (the Mac's shape): bubblewrap hides only
  places that exist when the box is made, by path. A `.env` in any project, a key a tool wrote
  since, a secret in a folder nobody listed would all be readable.
- **The project's git folder read-only at its top, as the developer first planned:** above. Every
  ref deletion fails, a stash pop among them.
- **The git folder's top writable, with stand-ins over each dangerous name:** a stand-in for a name
  that isn't there is made on the user's disk (an empty `commondir` in their `.git`), and a name
  nobody listed would be writable.
- **Atlas carrying its own bubblewrap:** Ubuntu 24.04 refuses it a user namespace.
- **Landlock instead of bubblewrap:** rules by path, no per-name rules either, and abstract-socket
  scoping needs kernel 6.12.
- **A network namespace (`--unshare-net`) to hide abstract sockets:** the job loses the internet,
  its packages and the model relay with it, unless Atlas carried a network proxy into the box.
- **Passing the filter as an extra standard stream of the spawn:** every place the app spawns a
  boxed command (the coding agent's turn, each git read) would need to know of it; the shell
  wrapper keeps the box's command a program and its arguments.
- **The user's own coding agents' folders for every agent, as on the Mac:** Atlas's coding agent
  would see the user's personal skills, which the Mac denies by name.

## Consequences

- **No local socket, so some tools break in a Linux job.** Blocked: the X server and the user's
  display, IBus, D-Bus, Docker, LXD, an SSH or GPG agent, and any other program's local socket,
  abstract or on disk. What breaks: full Chrome (its single-instance socket), so a job screenshots
  with Playwright's headless shell, as its brief says; a database or other service reached by a
  Unix socket, which a test must reach over TCP on localhost; tools that talk to a daemon (Docker,
  snaps, `systemctl --user`); a language server or test runner that listens on a Unix socket of its
  own (it can't open one either). A 32-bit program fails in the box, and io_uring is unavailable
  (Node's libuv and others fall back to the usual calls).
- **A file named as a secret inside a folder bound back is readable.** Only the known secret places
  just inside such a folder are hidden again; a `.env` deep in `~/.cache` or a `.pem` in a PATH
  folder are not. The home folder at large, where the user's projects and keys are, stays hidden.
- **The system outside the home folder is readable**, as on the Mac: data on another drive mounted
  outside `/media` and `/mnt` (a `/data` or `/srv`) included. Other users' home folders are as
  readable as their permissions make them.
- **Writes outside the bound places vanish.** A tool writing `~/.npmrc` or `~/.config/x` writes a
  throwaway folder, gone when that command's box ends. Each of the app's git reads runs in a box of
  its own; the coding agent's whole turn is one box.
- **A job can lock its own side copy** (`worktrees/<name>/locked`), which keeps `git worktree
  prune` from clearing it away. The Mac denies that file. Its `config.worktree` is guarded, but
  git outside the box reads it only for git run in the side copy itself, whose `.git` file the job
  can rewrite anyway.
- **Some git commands fail in a side copy** (measured above): deleting a branch or tag, renaming a
  branch, `gc`, moving a branch checked out elsewhere. A job can still make, move and reset its
  own branches and stash.
- **A packed-only branch checked out elsewhere leaves an empty folder** in the project's
  `refs/heads` after a job's box, until git outside updates that branch and removes it.
- **A link a job makes in the project's `refs` or `logs` stays there for the rest of its turn.**
  git the user runs in their checkout meanwhile (switching to a branch that wasn't checked out
  as the box was made, then committing on it) appends that branch's reflog through it. The
  clearing after the turn removes it; only the Mac's box refuses making one. A ref lock a job
  leaves in `refs` blocks the user's git on that branch the same way until the turn ends, and
  after it for as long as any process (a terminal, an editor) works in the project.
- **A branch checked out after the box is made isn't held** by that box; each of the app's git
  reads and each turn of the coding agent makes a new one.
- **Not measured:** Claude Code rewriting `~/.claude.json` by renaming a file over it, which a
  file bound in refuses ("Device or resource busy"); tools installed as snaps, which need
  `/run/snapd.socket`. Both are guesses at what may break, for the real-app pass.
- Proven on Linux by `tests/main/coding-jobs-linux-box-real.test.ts` (with this computer's
  bubblewrap) and anywhere by `tests/main/coding-jobs-linux-box.test.ts` and
  `tests/main/coding-jobs-bubblewrap.test.ts`.
