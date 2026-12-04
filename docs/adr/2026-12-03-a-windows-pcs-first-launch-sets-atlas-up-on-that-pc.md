# A Windows PC's first launch sets Atlas up on that PC

Status: accepted (2026-12-03, Windows ticket 05). Amends "Windows is unchanged" in
`2026-12-03-a-macs-first-launch-sets-atlas-up-on-that-mac.md`.

`scripts/install.ps1` (`2026-12-03-a-self-hosted-atlas-installs-on-windows-with-one-command.md`)
installs Atlas on a Windows PC with install.sh's contract. The app can now do on a PC what it does
on a Mac: Welcome, then Setting up Atlas on this PC, then Atlas.

## Decision

- **Windows runs Atlas here.** `runsHere` includes Windows, so Welcome offers Run on this PC, and
  Continue with Google or Microsoft sets Atlas up on the PC too. The words say PC where they said
  Mac: the checklist's "Keeping it running when your PC starts", the failures, Which AI and the
  update screen.
- **Windows PowerShell runs install.ps1** with `-NoApp -Machine`, hidden, from the user's own
  environment (Explorer gives a Windows app the user's whole environment, so no login shell is
  read). Stopping it stops its process tree with `taskkill /T`, as a negative pid does nothing on
  Windows.
- **Main's bundle carries install.ps1.** Release packaging carries only install.sh, and the Linux
  branch is changing it, so main imports install.ps1's text into its own bundle and writes it to
  the app's folder (`userData\install.ps1`) before each run, over any earlier copy. A development
  build runs the same copy, so it proves what a packaged app does. The script is ASCII, which
  Windows PowerShell reads right without a BOM.
- **Atlas's code is in local app data.** The app finds an installed Atlas in
  `%LOCALAPPDATA%\atlas` (or `ATLAS_INSTALL_DIR`), where install.ps1 puts it.

## Considered options

- **Carry install.ps1 beside install.sh in the app's resources.** It is where install.sh lives,
  but it edits release packaging, which waits for the Linux branch.
- **Download install.ps1 at first launch.** The same reasons the 2026-11-30 decision gave for
  install.sh: it needs the network and a public source before the first step.

## Consequences

- When release packaging takes install.ps1 into the resources, the bundled copy can go.
- The plans' programs (Claude Code, Codex) are pinned for a PC too (ticket 16): each vendor's
  x64 Windows build of the same version, `claude.exe` and `codex.exe` in `~/.local/bin`, which
  neither puts on the PATH, so the app and the engine both look there. On the PC both started,
  and the engine's checks reached the user's sign-in (Codex answered signed out; Claude Code's
  turn failed authentication) once Claude Code was given Windows's own folders. A chat on either
  plan still waits on a real subscription's sign-in to be proven on a PC.
