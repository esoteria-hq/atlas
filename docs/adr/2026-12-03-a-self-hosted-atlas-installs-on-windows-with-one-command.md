# A self-hosted Atlas installs on Windows with one command

Status: accepted (2026-12-03, Windows ticket 04).

`scripts/install.sh`
(`docs/adr/2026-11-29-a-self-hosted-atlas-installs-with-one-command.md`) installs Atlas on a Mac
or Linux computer. A Windows PC has no bash, no git and no launchd or systemd, so Windows gets its
own installer with the same contract:

```powershell
powershell -ExecutionPolicy Bypass -c "irm https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.ps1 | iex"
```

## Decision

- **`scripts/install.ps1`, for Windows PowerShell 5.1**, the PowerShell every Windows 10 and 11
  PC has. It takes install.sh's flags in either spelling (`-NoBrowser` or `--no-browser`), so
  the app can pass the same ones on both. It keeps install.sh's exit codes, `-Machine` lines and
  lock, and writes the same files the app reads (`.atlas-install`, `settings` with LF line ends,
  `client.json`). It is kept to ASCII, since Windows PowerShell reads a file without a BOM in the
  PC's own code page. The cloud computer in Docker isn't offered on Windows: `-CloudComputer`
  exits 4.
- **No administrator rights.** The code goes to `%LOCALAPPDATA%\atlas`, the profile stays in
  `~\.atlas`. uv 0.11.2's Windows zip and Chrome for Testing's `win64` zip are checked by
  SHA-256. uv is told not to register its Python in the Windows registry, so everything Atlas
  installs is in its folder.
- **The code is GitHub's zip of the ref, not a git checkout.** A Windows PC has no git, and a
  portable git would be another pinned download of about 40 MB used for one fetch. GitHub serves
  any branch, tag or commit as a zip, and writes its commit into the zip. A folder (`-From`) is
  copied as it is. Both are fetched beside the code first, so a fetch that fails leaves the
  running Atlas as it was. Then the running engine and Chrome are stopped, since Windows won't
  replace files a running program holds open, and the new files are mirrored over the old,
  keeping the Python environments.
- **Two Scheduled Tasks of the user's own** (`Atlas engine (<user>)`, `Atlas Chrome (<user>)`)
  start at the user's sign-in with their own rights. A Windows service would need admin rights.
  Each task runs `scripts/windows_service.py` under the install's `pythonw.exe`, so no console
  window shows. It loads `keys.env` into the program's environment, as the Mac's `/bin/sh` does,
  and sets Python's UTF-8 mode, which the engine's text files need on Windows. It starts the
  program again whenever it ends, at most every 10 seconds, as launchd's KeepAlive does. Its Job
  Object takes everything it started down with it, so a task's End or an uninstall leaves
  nothing running.
- **Each task also fires every minute.** While its service runner runs, Task Scheduler ignores
  the firing; if the runner itself was stopped, the firing starts it again. Task Scheduler's own
  "restart on failure" was tried on the test PC and doesn't restart a task whose program exits
  with an error, only one that fails to start. An update turns a task off before ending it, so
  the firing can't start it while files are replaced.
- **Chrome is the user's Google Chrome when it starts**, else Chrome for Testing. Chrome's
  sandbox runs its helpers as app containers, which can read only folders that grant them access.
  Google Chrome's installer grants its own folder; the installer grants Chrome for Testing's.
  Atlas's Chrome is tried once, headless, as on Linux. When Chrome for Testing can't start and
  no Google Chrome is installed, the installer exits 10 with `winget install --exact --id
  Google.Chrome` as the command that fixes it. A PC whose security settings stop programs in the
  user's own folders still lets one installed for everyone start.
- **No Windows app is published yet**, so without `-NoApp` the installer says so in a `next`
  line rather than downloading one.

## Considered options

- **A portable git (MinGit)** would keep install.sh's checkout and accept any git address. It
  is another pinned download for one fetch, and it can't sign in to a private repository without
  a terminal either.
- **A VBScript launcher run by `wscript.exe`**, as Hermes Agent's gateway uses. Windows is
  removing VBScript, and the install already has a Python without a console.
- **A PowerShell launcher** shows a console window at sign-in, and a console at sign-in can be
  sent the close event that ends it.

## Consequences

- **An update or uninstall stops the engine at once.** Windows has no signal like the one that
  lets a Mac's engine finish its runs' steps first. The engine handles this like a crash: its
  tasks wait for the next engine.
- **The default source must be public**, since GitHub's zip of a private repository needs a
  sign-in. Until then `-From` names a folder.
- **Intel and AMD PCs only.** An ARM64 PC exits 4 until the Windows release covers it.
- **Proven on a Windows 11 test PC with UAC off**, as its administrator account. A standard
  user registered both tasks; a standard user's sign-in starting them, and a restart, are still
  to be shown.
