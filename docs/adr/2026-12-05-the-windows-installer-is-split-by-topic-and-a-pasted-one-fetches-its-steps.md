# The Windows installer is split by topic, and a pasted one fetches its steps

Status: accepted (2026-12-05).

Amends `docs/adr/2026-12-03-a-self-hosted-atlas-installs-on-windows-with-one-command.md`, whose
installer was one file of about 1,060 lines, past `CODING_STANDARDS.md`'s 800.

## Decision

- **`scripts/install.ps1` is only the entry**: its contract (flags, exit codes, `-Machine`
  lines) and a loader. Its steps are files by topic in `scripts/install-windows/` (`common`,
  `system`, `code`, `profile`, `tasks`, `chrome`, `main`), each dot-sourced at the entry's top
  level so what they define is the script's own. A pinned download (uv, git, the Visual C++
  runtime, Chrome for Testing) goes through one step, `Get-PinnedZip`: download, check the
  SHA-256, unpack.
- **Run from a file, it reads its steps beside it.** The app carries `install-windows/` next to
  `install.ps1` in its resources (`scripts/package-desktop.mjs`), so a first launch, an update
  and the uninstaller run the same commit's steps, and a checkout's `-File` run reads its own.
- **Pasted (`irm … | iex`), it fetches its steps from GitHub at the commit main is on.** It
  reads main's commit from GitHub's git endpoint (`info/refs`, which needs no API token and has
  no rate limit), then each step from `raw.githubusercontent.com` at that commit. GitHub caches
  each raw file for up to five minutes, so steps fetched from `main` by name could mix two
  versions right after a change; a commit's files never change. A pasted install with no network
  to GitHub fails with exit 6, as fetching the code would. `ATLAS_INSTALL_PARTS` names another
  folder or address for them, for the tests and a branch's own proof.

## Considered options

- **One file, generated from the topic files and committed.** The pasted command would need no
  second fetch, but the file read and the file run would differ, and a check would have to keep
  them in step.
- **Pasted, download the code's archive and run its `install.ps1` from there.** One path for
  every run, but the archive is about 29 MB and the install fetches it again for the code.
- **Fetch the steps from `main` by name.** One request fewer, and a few minutes after each
  installer change a paste could load steps of two versions.

## Consequences

- A pasted install makes eight more small requests to GitHub before it starts.
- GitHub may serve the entry from main as it was up to five minutes before. A change that
  renames or removes a step file breaks a paste for those minutes, so add the new file in one
  change and remove the old one in a later one.
- A fork's pasted `install.ps1` still fetches esoteria-hq/atlas's steps unless
  `ATLAS_INSTALL_PARTS` says otherwise; a fork run from a file reads its own.
- `scripts/check_changes.py` now measures `.ps1` files, so no step grows past 800 lines.
