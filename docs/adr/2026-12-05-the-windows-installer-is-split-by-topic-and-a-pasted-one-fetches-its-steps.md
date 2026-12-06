# The Windows installer is split by topic, and a pasted one fetches its steps

Status: accepted (2026-12-05).

Amends `docs/adr/2026-12-03-a-self-hosted-atlas-installs-on-windows-with-one-command.md`, whose
installer was one file of about 1,060 lines, past `CODING_STANDARDS.md`'s 800.

## Decision

- **`scripts/install.ps1` is only the entry**: its contract (flags, exit codes, `-Machine`
  lines) and a loader. Its steps are files by topic in `scripts/install-windows/` (`common`,
  `system`, `code`, `profile`, `tasks`, `chrome`, `main`), each dot-sourced at the entry's top
  level so what they define is the script's own. A pinned download (uv, git, Chrome for
  Testing) goes through one step, `Get-PinnedZip`: download, check the SHA-256, unpack. The
  Visual C++ runtime, which Microsoft serves unpinned, is checked by its signature instead.
- **Run from a file, it reads its steps beside it.** The app carries `install-windows/` next to
  `install.ps1` in its resources (`scripts/package-desktop.mjs`), so a first launch, an update
  and the uninstaller run the same commit's steps, and a checkout's `-File` run reads its own.
- **Pasted (`irm … | iex`), it runs main's installer, steps and code at one commit.** What GitHub
  serves for the pasted address is `main`'s `install.ps1` by name, which GitHub caches for up to
  five minutes, so right after a change it can be older than `main`. It reads main's commit
  from GitHub's git endpoint (`info/refs`, which needs no API token and has no rate limit), once,
  then fetches `install.ps1` itself at that commit and runs it. The branch's name is matched case
  and all: anyone who can push could make a `MAIN`, which GitHub lists before `main`. The fetched
  copy gets the commit as its first two arguments, `-PastedAt <commit>`, which only a copy with no
  file takes; nothing passes through the user's PowerShell, where a paste's variables stay after
  it ends. That copy holds the list of steps,
  fetches each step at the same commit, and fetches the code at it when no `-Ref` names another
  (the commit isn't remembered as the ref, so the next paste takes main's newest). A commit's
  files never change, so the installer, its steps and the code are one version. A reply that
  names no commit for `main`, or no network to GitHub, fails with exit 6 and says which; it never
  falls back to fetching by name. `ATLAS_INSTALL_PARTS` names another folder or `https://`
  address for the steps, for the tests and a branch's own proof; the app removes it from the
  installer's environment, and its uninstaller from its own, so a packaged app always runs the
  steps it carries.

## Considered options

- **One file, generated from the topic files and committed.** The pasted command would need no
  second fetch, but the file read and the file run would differ, and a check would have to keep
  them in step.
- **Pasted, download the code's archive and run its `install.ps1` from there.** One path for
  every run, but the archive is about 29 MB and the install fetches it again for the code.
- **Fetch the steps from `main` by name.** One request fewer, and a few minutes after each
  installer change a paste could load steps of two versions.
- **Fetch the steps at main's commit, but run the pasted `install.ps1`.** One request fewer, but
  the pasted copy, which holds the list of steps, could be minutes older than the steps, and the
  code fetched as `HEAD` could be newer than both.

## Consequences

- A pasted install makes nine more small requests to GitHub before it starts.
- GitHub may serve the pasted `install.ps1` as it was up to five minutes before. Only its
  commit lookup and the fetch of `install.ps1` at that commit run from it, so that part must keep
  working for older and newer copies alike: it hands the commit to the copy it runs as
  `-PastedAt <commit>`, and a copy given none looks main up itself.
- A fork's pasted `install.ps1` still runs esoteria-hq/atlas's installer and steps unless
  `ATLAS_INSTALL_PARTS` names the fork's steps; a fork run from a file reads its own.
- `scripts/check_changes.py` now measures `.ps1` files, so no step grows past 800 lines.
