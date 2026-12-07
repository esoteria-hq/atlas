# The Mac and Linux installer is split by topic, and a piped one fetches its steps

Status: accepted (2026-12-05).

Amends `docs/adr/2026-11-29-a-self-hosted-atlas-installs-with-one-command.md`, whose installer
was one file of about 1,800 lines, past `CODING_STANDARDS.md`'s 800. It takes the shape
`docs/adr/2026-12-05-the-windows-installer-is-split-by-topic-and-a-pasted-one-fetches-its-steps.md`
gave the Windows installer.

## Decision

- **`scripts/install.sh` is only the entry**: its contract (flags, exit codes, `--machine`
  lines) and a loader. Its steps are files by topic in `scripts/install-unix/` (`common`,
  `system`, `code`, `profile`, `services`, `processes`, `chrome`, `chrome-problems`, `app`,
  `main`), each read into the entry's shell, so what they define is the script's own and the
  Docker image's start (`scripts/docker/start.sh`) still reads `install.sh` with `.` for its
  steps. A pinned download (uv, Chrome for Testing) goes through one step, `fetch_pinned`:
  download, then keep only when the SHA-256 is the pinned one.
- **Run from a file, it reads its steps beside it.** The Mac and Linux releases carry
  `install-unix/` next to `install.sh` in their resources (`scripts/package-desktop.mjs`), and
  the Docker image takes it (`.dockerignore`), so the app's first launch and updates, a checkout
  and the container run one commit's steps.
- **Piped (`curl … | bash`), it runs main's installer, steps and code at one commit.** It reads
  main's commit from GitHub's `info/refs` once, matching `refs/heads/main` case and all, fetches
  `install.sh` at that commit and runs it in its own place with `--pasted-at <commit>`, which only
  a copy with no file takes. That copy holds the list of steps, fetches each at the commit, and
  fetches Atlas's own repository at it when no `--ref` names another; the settings keep no ref, so
  the next piped install takes main's newest. A reply that names no commit for `main`, or a file
  it can't fetch, ends with exit 6 and says which; it never falls back to fetching by name.
  `ATLAS_INSTALL_PARTS` names another folder or `https://` address for the steps, for the tests
  and a branch's own proof; the app leaves it out of the installer's environment.

## Considered options

The Windows ADR's, for the same reasons: one generated file kept in step by a check, the code's
archive, and steps fetched from `main` by name. Two more were bash's own:

- **Read each fetched step with `. <(curl …)`.** macOS's bash 3.2 reads nothing from a process
  substitution with `.`, so a piped install there would load no steps. Each is read with `eval`
  instead.
- **Fall back to fetching the steps when a file has none beside it.** A lone downloaded
  `install.sh` would still work, but an app whose package lost its steps would run main's steps
  against its own release's code. A file with no steps beside it ends with exit 6.

## Consequences

- A piped install makes twelve more small requests to GitHub before it starts.
- GitHub may serve the piped `install.sh` as it was up to five minutes before. Only its lookup
  and the fetch of `install.sh` at the commit run from it, so that part must keep working for
  older and newer copies alike.
- `install.sh` downloaded alone and run as a file no longer installs: it says where it looked for
  its steps and ends 6. The one-command install pipes it, and a checkout and the app have their
  steps beside it.
- `scripts/check_changes.py` now measures `.sh` files, so no step grows past 800 lines.
