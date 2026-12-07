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
- **Atlas brings its own git.** The Rolodex keeps its pages in git, and a PC has none. Git for
  Windows's MinGit 2.56.1, the git made for programs to carry, is fetched into the install's
  folder and checked by SHA-256. Windows finds a program the engine starts on the engine's own
  PATH, not on the PATH the engine gives it, so the engine's task puts that folder first on the
  engine's PATH; `atlas.paths.PROGRAMS` is left as it is.
- **Atlas brings the Visual C++ runtime its packages need.** A PE import scan of everything it
  installs found onnxruntime (loaded by markitdown's file-type check, so by every Word and slide
  read) importing `msvcp140.dll`, which Python doesn't carry and a PC without the runtime lacks;
  Python carries `vcruntime140.dll`. Installing Microsoft's runtime needs admin rights, so the
  installer downloads Microsoft's `vc_redist.x64.exe` from Microsoft
  (`https://aka.ms/vc14/vc_redist.x64.exe`) and doesn't run it. It takes `msvcp140.dll` and
  `msvcp140_1.dll` out of the bundle's x64 package and puts them in the install's Python folder,
  where Windows looks before System32. The link always serves Microsoft's newest, so instead of a
  pinned hash the bundle is checked for a signature of its own that chains to Microsoft's root. A
  Windows catalog chains there too, but it also vouches for third parties' drivers. Each file is
  checked for a valid signature under Microsoft's root, its own name, Microsoft Corporation as its
  maker, version 14.40 or newer, and x64 as its processor. Windows reports a catalog's signature
  for any file whose hash a catalog on the PC lists, so a file's catalog signature counts; its name
  and maker refuse a third party's driver. A Python folder missing either file, or holding one
  that fails the check, gets fresh ones, so raising the floor updates every install.
- **The code is GitHub's zip of the ref, not a git checkout.** GitHub serves any branch, tag or
  commit as a zip, and writes its commit into the zip. A folder (`-From`) is copied as it is.
  Fetching with the install's own git would take any git address, but it comes in with the
  packages, after the code. Both are fetched beside the code first, so a fetch that fails leaves the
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

- **The user's own Git for Windows.** Most PCs have none, and Atlas would then need a step the
  user does by hand.
- **Git for Windows's PortableGit**, as Hermes Agent brings, is a self-extracting program with a
  shell and tools Atlas doesn't use. MinGit is a plain zip.
- **A VBScript launcher run by `wscript.exe`**, as Hermes Agent's gateway uses. Windows is
  removing VBScript, and the install already has a Python without a console.
- **A PowerShell launcher** shows a console window at sign-in, and a console at sign-in can be
  sent the close event that ends it.

- **Running Microsoft's runtime installer** (`vc_redist.x64.exe`) installs for the whole PC and
  needs admin rights.
- **The `msvc-runtime` wheel on PyPI**, which the installer used first, is a third party's
  repackaging of Microsoft's files. Microsoft lets only a Visual Studio license holder distribute
  them with their own program, so taking them from that wheel gave Atlas no license.
- **The bundle's own `/layout`** copies only the bundle itself, since its packages are inside it.
  **`msiexec /a`** unpacks the package without admin rights, but it waits on any other install,
  and a quoted `TARGETDIR` with a space makes it show its usage dialog and hang. So the installer
  reads the package's file table through Windows Installer's COM object and unpacks the two files
  with `expand.exe`.

## Consequences

- **Atlas distributes none of Microsoft's runtime.** The user's PC downloads it from Microsoft, so
  the files come to the user under Microsoft's own terms for the Redistributable. Atlas needs no
  Visual Studio license for them (`THIRD_PARTY_NOTICES.md`).
- **The runtime is Microsoft's newest at install time and isn't pinned.** A Microsoft release that
  breaks it would show in every new install. The test that downloads the real bundle catches a
  change to its layout. Taking the files out depends on the bundle's WiX Burn layout. A bundle
  without that layout ends the install with exit 7 and says why.

- **An update or uninstall stops the engine at once.** Windows has no signal like the one that
  lets a Mac's engine finish its runs' steps first. The engine handles this like a crash: its
  tasks wait for the next engine.
- **The default source must be public**, since GitHub's zip of a private repository needs a
  sign-in. Until then `-From` names a folder.
- **Intel and AMD PCs only.** An ARM64 PC exits 4 until the Windows release covers it.
- **Proven on a Windows 11 test PC with UAC off**, as its administrator account: install, update,
  restarts, browsing and uninstall. A user without admin rights ran the whole install and
  registered both tasks, with no session of their own to start them in. Their sign-in starting
  the tasks, and a restart of the PC, are still to be shown.
