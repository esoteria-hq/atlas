# verify-atlas on Linux

The `verify-atlas` skill without a Mac: the engine and the built desktop app, its window on a
virtual screen (Xvfb), driven over DevTools as on the Mac. Tried 2026-11-08 on linux/arm64 and
linux/amd64 with `up --fixture productivity` and the "a discarded reply stays discarded" case of
`features/approvals.md`: same accessibility tree as the Mac run.

## In this checkout's container

```sh
infra/verify-linux/verify up --fixture productivity     # every driver command, as in the skill
infra/verify-linux/verify screenshot needs-you/open
infra/verify-linux/verify exec sqlite3 -readonly .verify/linux/<run>/home/atlas.db 'select …'
infra/verify-linux/verify down                            # end the run and remove the container
```

`verify` builds the image (from this folder's `Dockerfile`, `apt-packages.txt` and `keeper.sh`)
and starts one container per checkout, so verifiers in separate worktrees run side by side. It
installs the Linux packages once per lockfile into shared volumes, kept apart from the Mac's own.
A run's evidence and logs land in `.verify/linux/<run>/`, and the paths it prints are the Mac's.

A run's profile (`.verify/<run>/home` in the container) stays on the container's own disk, never
on the folder Docker shares with the Mac: there SQLite lost writes when two processes wrote at
once (`seed` while the engine ran left 7 to 16 of 17 cards, and once "database disk image is
malformed", 2026-11-08 and 09). The Mac has no copy of it: read or change it in the container with
`verify exec <command>…`, which runs at the repo and takes the Mac's `.verify/linux/<run>/…`
paths, with `ATLAS_HOME` set to the profile of the run the first such path names, else of
`--run <id>` (`verify exec --run <id> uv run python .claude/skills/verify-atlas/seed-question.py`),
else the latest run's. A feature page's `ATLAS_HOME=.verify/<run>/home <command>` is
`verify exec <command>` here: run on the Mac it makes a new empty profile. Copy what the proof
needs into the run's `evidence/` before `down`, which deletes the profile.

`up` builds the desktop while the engine starts, and skips the build when nothing it
reads changed since the last one, or when another checkout's container has built the same
files (kept in the `atlas-verify-builds-<arch>` volume, by the content of everything the build
reads; `docker volume rm` it to build afresh); it waits for the engine and the window as long as each
lives, up to five minutes, and prints how long it took. In the container `uv run` doesn't sync
(`verify` syncs once per lockfile): syncing on each call rebuilt the project into the shared
environment, about a minute under load. Measured 2026-11-09 on a Mac loaded to 20–35: 43–46 s
with nothing to build, 105 s with a build, and 257 s at load 40, past the old fixed 90 s wait.

### Every run ends with `down`

A container goes once nobody uses it:
- `verify down` ends the run and removes the container;
- a container stops itself (and goes, its run's profile with it) after `ATLAS_VERIFY_IDLE_MINUTES`
  minutes, 60 by default and read at `up`, with no `verify` command and none running; 60 so a
  verifier waiting on CI keeps its run;
- each `verify up` removes, of the containers your account started, the ones whose checkout is
  gone, that exited, or that went their own limit unused (`verify prune` does it alone). It leaves
  a container another `up` has created but not yet started, one Docker can't describe, and every
  other account's on a shared computer.

A command other than `up` on a checkout with no container says so and starts nothing; `up` again.

Plan about 2–3 CPUs and 0.6 GB per run; this Mac holds about four at once.

## The smoke case

`smoke.sh` drives one card through Needs you, failing on the first step that doesn't show:

```sh
V=infra/verify-linux/verify infra/verify-linux/smoke.sh                     # in the container
xvfb-run -a --server-args="-screen 0 1920x1200x24" infra/verify-linux/smoke.sh   # on a Linux machine
```

CI's `real-app` job runs the second form on every PR that changes code, on Blacksmith's Ubuntu 24.04 with the same
`apt-packages.txt`, and keeps the run's evidence and logs.

## Explore

Run the nightly checks locally in Docker from the repository root.

```sh
V=infra/verify-linux/verify EXPLORE_TIME=20m infra/verify-linux/explore.sh suite
```

Each case starts a fresh scripted productivity profile, connects simulated accounts, seeds
sample data and tears down the profile. Replace `suite` with a case name to run it alone.

| Case | What it verifies |
| --- | --- |
| `approvals` | Undo after double-clicking Send keeps the draft pending. Sending again delivers the edit once. Discard sends nothing. |
| `chats` | Switching chats keeps messages and drafts separate. Reload preserves a draft and a deletion. |
| `routines` | Only the enabled routine runs when two are due. Linear stops accepting events after disconnect. |

The suite then replays saved regressions and runs [Bombadil](https://github.com/antithesishq/bombadil).
Omit `suite` to run only random exploration. The default is ten minutes locally and twenty minutes
nightly on main. The report counts screen visits, actions, broken rules and resource growth.
A failed case fails the suite even if later cases pass.

### Reproduce a failure

1. Download the run's `explore-evidence` artifact into `.verify/linux/` within seven days.
   Read `explore-output.log` for the failed case or the original trace directory.
2. Run the named case or replay a trace on a fresh profile.

```sh
V=infra/verify-linux/verify infra/verify-linux/explore.sh --reproduce ".verify/linux/<run>/evidence/<trace>.bin"
```

The suite retries a random rule violation or resource failure once on a fresh profile and
keeps the original failure status. A replay can diverge. When the same rule fails first again,
the replay writes a compact `evidence/regression/trace.jsonl`. Check the actions and screenshots
before adding the test. Save the shortest verified trace under
`infra/verify-linux/regressions/<case>/trace.jsonl` with the fix. The suite picks it up automatically.
For timing or resource failures, write a focused check with a positive control.

## What stays on the Mac

No model key goes in, so only the scripted fixtures run. The Mac's own features stay there:
- Files (Spotlight, Full Disk Access);
- Glances and the Dictate/Compose keys (the native helper);
- meeting capture, the menu bar and passkeys;
- the Mac's own apps (Mail, Notes, Messages, Contacts, commands);
- anything a feature file leaves to a person.

How it looks differs a little from the Mac:
- the window is drawn at 1x and shows a scrollbar the Mac hides;
- the key hints stay the Mac's (`⌘K`, `⌥ Space`);
- times read in the container's time zone (UTC).

Electron starts with `--no-sandbox` there, since Chromium's sandbox can't start as root in a
container; the driver adds it on Linux only.
