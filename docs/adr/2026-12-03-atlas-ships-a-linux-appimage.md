# Atlas ships a Linux AppImage

Status: accepted (2026-12-03).

Atlas is going public to reach as many people as it can, and its engine already installs and runs
on Linux (`scripts/install.sh`). Its app ran there only in development and verify runs: a release
built the Mac app alone, and the installer told a Linux user the app "runs on a Mac or Windows".
Hermes Agent, the open-source agent we compared against, ships a Linux AppImage beside its Mac and
Windows apps.

## Decision

- **One AppImage per Linux chip, x64 and arm64**, each built on that chip by the release
  (`.github/workflows/desktop-release.yml`, `ubuntu-24.04` and `ubuntu-24.04-arm`). An AppImage is
  one file that runs on most distributions with nothing to install, and it is both the download
  and what the app updates itself from. `scripts/package-desktop.mjs` holds what each computer
  builds in one table (`BUILDS`): its chips, the arch it builds for, signing, and its native
  helper.
- **The static AppImage runtime** (electron-builder's `toolsets.appimage: "1.0.3"`). The legacy
  runtime needs libfuse2, which Ubuntu 22.04 and later don't install: on a stock Ubuntu 24.04 the
  AppImage stopped at "dlopen(): error loading libfuse.so.2" (measured 2026-12-03); with the static
  runtime it opened there.
- **No code signature and no helper on Linux.** Linux has no code-signing system an AppImage can
  use, and Atlas has no Linux native helper yet (`desktop/native/contract.md`), so no key the
  helper hears works there: only the chords Electron's global shortcuts hold, Compose's Alt+Space
  and Dictate's backup Alt+Shift+Space (measured 2026-12-03). The release stamp says both apart: `release` (a build a release
  may carry, never a smoke build) and `signed` (code-signed). `scripts/publish_desktop.py` holds
  each target to its own rules in one table (`TARGETS`): Linux needs a release build, not a
  signature.
- **Feeds and downloads per chip**: `stable/linux/<arch>/latest-linux.yml` (`latest-linux-arm64.yml`
  for arm64, as electron-updater names it) and the always-newest
  `stable/linux/<arch>/Atlas-latest.AppImage`, saved as `Atlas.AppImage`, written last like the
  Mac's DMG.
- **Only the AppImage updates itself** (`main/appimage.ts`). APPIMAGE alone can be left over from
  another AppImage that started Atlas, so Atlas updates only when it runs inside the APPDIR the
  runtime mounted (Hermes Agent's `ownAppImage`, the same rule). electron-updater checks the
  download's SHA-512 against the feed, whose signature Atlas checked first; then Atlas reads the
  stamp inside the downloaded AppImage and installs it only when it names the checked release. To read the stamp
  it runs the download's own AppImage runtime, not the app, with `--appimage-extract
  resources/atlas-release.json`, which takes out that one file. Installing runs the download
  moments later anyway. Reading the stamp from the AppImage's squashfs without running anything
  is a possible later improvement.
- **The release checks the AppImage as people run it**: through its own start-up, unpacked first
  (`APPIMAGE_EXTRACT_AND_RUN=1`, for a runner with no FUSE), under Xvfb, with
  `scripts/verify-desktop-package.py`, which expects no helper on Linux.

## Considered options

- **.deb and .rpm packages.** They need root to install, one per family of distributions, and
  updates through the system's package manager rather than the app. They can come later for
  people who want them.
- **Flatpak or Snap.** Their sandboxes would stand between Atlas and its engine's files and
  services, and Snap Chromium is already refused by the installer.
- **Hermes's payload unpacked to `$XDG_DATA_HOME`.** Hermes copies its agent out of the AppImage so
  its command and service outlive the mount. Atlas's engine is installed apart, by the installer,
  so the app has nothing to keep running after it quits.

## Consequences

- **The capsule hides between takes on Linux.** On a Mac and Windows it stays shown at opacity
  0 (`docs/adr/2026-10-14-the-capsule-is-a-system-wide-panel-hidden-from-recordings-light-only.md`);
  a Linux desktop with no compositor draws a transparent window black, so there it showed as a
  black box from launch (measured 2026-12-03). It shows only while it shows a view: Compose's key
  and Dictate's backup key open it there.
- **Chromium's sandbox is off on stock Ubuntu 23.10 and later.** Ubuntu's AppArmor refuses the
  unprivileged user namespaces Chromium's sandbox needs, and an AppImage can't carry a setuid
  helper, so the AppImage's start-up runs the app with `--no-sandbox` there, as most Electron
  AppImages do (measured on Ubuntu 24.04, 2026-12-03). The window loads Atlas's own pages; the web
  is browsed in Atlas's Chrome, apart from it. An AppArmor profile installed with root would let
  the sandbox run.
- **Updating replaces the file in place**, which needs its folder writable. Atlas moves the new
  AppImage in beside the old one, then renames it over the old one in one step, as Hermes does:
  a move that fails leaves the old AppImage in place (electron-updater deletes the old file
  first). The new copy starts only once the old Atlas has ended, from a shell outside the
  mount that closes every descriptor it inherited (`main/appimage.ts`): started by Atlas itself,
  as electron-updater starts it, it held the old runtime's keepalive pipe and crash reporter's
  socket, so the old copy's mount, deleted file and crash reporter ran beside it (measured
  2026-12-03). A Quit with an update ready installs it and stays closed.
- **Linux feeds are signed by Esoteria's release key**, which the app and the one-line installer
  check before they take an AppImage: the feed's SHA-512 alone came from the same site as the
  AppImage (`docs/adr/2026-12-04-linux-updates-are-signed-by-esoterias-release-key.md`).
- **The release builds three apps**, and the Linux ones add two runners to each release.
- Not yet: a Linux native helper. Linux words where the app said "Mac" came after: the first
  launch and updating Atlas say "this computer", keys are named as on Windows, Let Atlas in and
  the menu bar are gone, and the device line says `linux`. The installer without
  a systemd user session came after
  (`docs/adr/2026-12-03-a-self-hosted-atlas-runs-without-systemd.md`).
