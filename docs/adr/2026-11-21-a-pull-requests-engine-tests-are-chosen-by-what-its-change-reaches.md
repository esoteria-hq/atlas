# A pull request's engine tests are chosen by what its change reaches

Status: accepted (2026-11-21).

On a pull request, the engine's test shards run only the test files the change can reach
(`scripts/selected_tests.py`, Linear ESO-306). A push to main and the merge queue run every file,
so a change the selection misses still meets the whole suite before it reaches main
(`docs/adr/2026-11-21-main-takes-changes-only-through-a-merge-queue.md`). Selection only narrows
the PR's feedback; it never checks less on main.

A changed file reaches a test file in one of four ways:

- **A Python module, by the import graph.** Every import counts, inside a function too; a module
  named in a string counts as imported where the string is written; a test imports every
  conftest.py above it; listing a package's modules imports them all. A dynamic import none of
  these follow must be listed in the script with how its target is still reached, or its test
  fails.
- **Any other file of a tooling folder** (verify-atlas, evals, scripts, formal), by the code
  outside the engine that reads it as text, and the tests that reach that code. That code spells
  the folder, lives in it, or walks a folder holding the file. The engine can't read these
  folders. It reaches outside `atlas/` only through `atlas/paths.py`, which names none of them,
  and a test holds that.
- **An input that only code outside the engine reads as text**, the same way. The script lists
  these inputs: the renderer's `app/` folder, the workflows except `ci.yml`,
  `.github/ci-budgets.json`, `THIRD_PARTY_NOTICES.md`, and `cloud_computer/` except its wire.
  Tests hold that `atlas/paths.py` names none of them and that no test or engine module imports
  the cloud computer's package.
- **An input that changes no test** (the shard times), by the tests of the code that names it.

Everything else reruns every file: an input on the script's rerun-everything list (what every
test runs on, how the tests are run and dealt, the engine's own data, the desktop files the engine
reads), and any path the script can't place.

Code walks a folder when it lists files below a path it built. The script follows a path that
climbs from the file's own place or from a module it imports (`.parent`, `.parents[n]`, `dirname`,
`..`), a root bound at the top of any module the file imports however the file uses it, the
working folder (pytest's root among them), and git listing there.

The rule is sound only as far as static reading goes. It doesn't see a root a function or a
fixture returns, a root taken from an environment variable, a root handed to a helper as a
parameter, or a path the engine builds from an `atlas/paths.py` helper without spelling the
folder. When a test reads a file that way, the selection misses it on its pull request. A test
lists every file that lists files and names a root (`__file__`, or a name like `ROOT` or `REPO`)
yet walks no folder of the repo but its own, so such a file fails it until the script learns
where its root lands. That test can't flag a file that also climbs to some other folder, or one
whose root has no such name. The merge queue's full run catches the rest, and the proof on
ESO-306's pull request shows a change hidden from static reading going green on its PR and red
in the full run.

## What it narrows

Replayed over the last 60 merged PRs (21 Nov 2026), 6 narrowed (to 78 to 88 test files in two or
three shards), 15 changed engine Python that every test reaches, 36 touched an input that reruns
everything, and 3 ran no engine tests. Every test loads most of the engine through the shared
conftest (it reaches 1,571 of 1,753 engine files), so engine changes don't narrow until tests
load less (Linear ESO-307).

**25 Nov 2026 (Linear ESO-422).** That was too hopeful: by then none of the last 100 merged PRs
narrowed. `scripts/shard_parts.py`, which every test imports through `tests/conftest.py`, lists
the test files to deal them and so counted as reading every file, which made every changed file
reach every test. It now reads none, as a file that lists names only, and a test holds that no
code every test imports walks the repo. And `tests/durations.json`, which deals the files into
shards and changes no test, no longer reruns everything: it selects the tests of the code that
names it. Replayed over the last 100 merged PRs, of the 93 that ran engine tests, 25 now narrow
(85 to 150 test files in two to four shards) where none did; 48 rerun everything for an input
(56 before) and 20 run every shard (37 before). A narrowed PR still runs about 100 files: those
reaching the code that walks the repo and so reads every file as text, a few of them only by how
their strings read (a fake that runs `git ls-tree` on its own scratch repo, a Slack thread named
`ROOT`).

**25 Nov 2026 (Linear ESO-425).** The selection now reads where code walks, and inputs that only
code outside the engine reads as text select that code's tests (the rule above). A climb by
`parents[n]` counts as n + 1 folders up; it was read as one. Git listing counts as listing the
repo unless every command the file starts gets a folder of its own, and a test lists the one file
that does. So the Slack thread named `ROOT` and the fake's scratch repo no longer read every file.

Replayed over the same 100 merged PRs, of the 93 that ran engine tests:

- 32 narrow, where 25 did. They run 25 to 235 test files, 26 of them in one shard.
- 41 rerun everything for an input, where 48 did.
- 20 run every shard.
- The selected test time is 66.88% of running every file for each PR, from 76.67%.

Checked against a recording of the files each test reads, one more past pull request (#444) now
leaves out tests it ran before. They are three listings that an added file can't fail. One is in
`tests/test_log_lines.py`, which lists pytest's own path folders through the import system. Two
are in `tests/scripts/test_shard_parts.py`, which compares a listing with a plan built from the
same listing. Main already leaves out the same kind on four other pull requests.

These still rerun everything:

- What every test runs on, or how the tests run: `pyproject.toml`, `uv.lock`, `.python-version`,
  `tests/conftest.py`, `tests/waits.py`, `scripts/check`, `scripts/test.sh`,
  `scripts/shard_parts.py`, the selection and `scripts/ci_changes.py`.
- `ci.yml`, which decides how every engine test runs.
- The rest of `.github/`, because the engine test job runs its `desktop-packages` action, which
  installs what the Canvas compiler's tests need.
- The engine's data (`atlas/`, `skills/`, `config/`, `cloud_computer/wire.json`), which modules
  every test loads read.
- The Canvas compiler and its packages (`desktop/canvas/`, `desktop/src/canvas/`,
  `desktop/package.json`, `desktop/bun.lock`), which node reads where the selection can't see.
- The other desktop files tests load by path.
- `infra/` beside the server's modules, and test data under `tests/`.
- Paths the selection can't place, such as `.gitignore`, `hk.pkl` and `.githooks/`, which git
  and hk read.

## Considered Options

- **Coverage of each test file on main's runs**: narrows by what each test ran rather than
  imported, but 33 of the 35 engine PRs above changed code that runs at import time, which every
  test runs; it would add a map to keep fresh and narrow little more.
- **Every PR runs the whole suite**: what this replaces; the queue already guarantees it before
  main, so running it on every PR push too only delays the PR's result.
