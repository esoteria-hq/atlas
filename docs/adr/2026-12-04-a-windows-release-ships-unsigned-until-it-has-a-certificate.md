# A Windows release ships unsigned until it has a certificate

Status: accepted (2026-12-04).

Amends `docs/adr/2026-10-10-desktop-updates-use-signed-packages-and-independent-releases.md`,
which held every desktop package to a code signature, so Windows waited for a certificate while
Atlas went public for everyone on any computer.

## Decision

- **Windows releases now, unsigned.** A release builds the per-user NSIS installer for Windows x64
  and publishes it (`stable/win32/x64/latest.yml`, `Atlas-latest.exe`). It is signed only when
  one way of signing is given whole: a certificate file (`CSC_LINK`, `CSC_KEY_PASSWORD`) or Azure
  Trusted Signing (the `AZURE_*` service principal and its endpoint, account and profile), each
  with `ATLAS_WINDOWS_PUBLISHER` (`scripts/windows-release.mjs`). The stamp says which, and the
  publisher takes a Windows release either way (`scripts/publish_desktop.py`, `TARGETS`).
- **Unsigned, no publisher.** electron-updater checks each update's signature against the
  publisher in the installed app's `app-update.yml`. An unsigned build that named one would refuse
  every update after it (`ERR_UPDATER_INVALID_SIGNATURE`), so the build refuses a publisher without
  a signature, and writes none. An unsigned update is held to the feed's SHA-512 over HTTPS and to
  the release identity in the installer, as an AppImage is.
- **Uninstall removes what the app set up, not the user's data.** The NSIS uninstaller runs the
  app's own `install.ps1 -Uninstall` (the engine, its two Scheduled Tasks, its code and the
  engine's browser settings in `%TEMP%`), and removes the login item, the app's data and its
  downloaded updates; `~\.atlas` stays, as `install.sh --uninstall` keeps it. electron-builder
  runs the installed version's uninstaller on every update too, so all of that runs only when it
  isn't an update (`${ifNot} ${isUpdated}`).
- **A Windows release closes Electron's ways in.** Its fuses turn off running Atlas as Node,
  `NODE_OPTIONS` and the inspector flags, and load only `app.asar`, checked against the digest in
  `Atlas.exe`. A smoke build keeps them open for verify-atlas, which drives a packaged app
  through Chromium's debugging port. Nothing in the app may run Electron as Node: the clock's zone is read in
  a utility process instead.

## Considered options

- **Wait for a certificate:** no SmartScreen warning, but no Windows user for as long as it takes.
- **A self-signed certificate:** Windows trusts it no more than no signature, and changing to a
  real one later would change the publisher every installed app checks, refusing that update.

## Consequences

- SmartScreen shows "Windows protected your PC … Unknown publisher" on the first run of the
  download, and the user chooses More info, Run anyway (measured on a clean Windows 11 PC,
  2026-12-04). Edge flags the download too.
- An unsigned Atlas accepts a signed update, since it checks no publisher. Once releases are
  signed they must stay signed by the same publisher: a signed Atlas refuses an unsigned update.
- Mac and Linux releases kept Electron's default fuses until each was proven with them; since
  2026-12-06 every release sets the fuses a Windows release does (`scripts/desktop-fuses.mjs`).
  Linux's Electron ignores the integrity fuse, so a Linux release loads only `app.asar` but
  checks no digest; a Mac or Windows release checks it.
