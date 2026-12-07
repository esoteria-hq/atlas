# An ARM PC runs Atlas natively and its engine as x64

Status: accepted (2026-12-04).

Windows PCs with ARM processors (Snapdragon) are sold as ordinary Windows 11 laptops, and Atlas
goes public for everyone on any computer. Four of the engine's locked packages have no build for
Windows on ARM: onnxruntime 1.20.1 (no source either; its first ARM wheels, 1.24.2, drop Intel
Macs), cryptography 50.0.2 (held below 51), httptools 0.8.0 and claude-agent-sdk 0.2.189. Chrome
for Testing has no ARM build for Windows.

## Decision

- **The app and its helper are ARM programs.** A release builds an installer for each PC chip,
  x64 and arm64, each on its own chip, where its packaged app and helper run in the checks
  (`desktop-release.yml`, GitHub's `windows-11-arm`), and publishes each to its own feed
  (`stable/win32/arm64/latest.yml`, `Atlas-latest.exe`). The helper is published for `win-arm64`.
- **The engine side is x64 on every PC.** `install.ps1` fetches the same x64 uv, git, Visual C++
  runtime and Chrome for Testing on an ARM PC as on an x64 one, and names the x64 Python to uv
  (`cpython-3.12-windows-x86_64-none`), so the engine and Atlas's Chrome's service install the x64
  packages the lockfile pins. Windows 11 runs them on ARM. An installed Google Chrome, which is an
  ARM program on an ARM PC, is still used first.
- **Windows 10 on ARM is refused.** It can't run x64 programs, so the installer exits 4 before
  anything and says the PC needs Windows 11; the app's setup screen says so too.
- **The user's own Claude Code and Codex are their ARM builds**, which the app installs as on any
  computer (`plan-installs.ts`).

## Considered options

- **An ARM engine:** waits on four packages. onnxruntime's ARM wheels mean dropping Intel Macs or
  holding two pins; the others would need building from source on each PC, which needs a compiler
  a PC doesn't have.
- **The whole app as x64:** one installer for both chips, but the app and helper go through
  emulation too, when Electron and .NET both build for ARM.
- **ARM git, or an ARM uv:** each a second pin to keep for a program the x64 engine starts or that
  only installs it; nothing measured says the emulated ones are too slow.

## Consequences

- The engine runs under emulation on an ARM PC: slower to start and to install its packages than
  natively. Moving to an ARM engine is a change of `$Python` once every package has an ARM wheel.
- Chrome for Testing's first start on an ARM PC now and then sticks rather than runs slow, so
  `install.ps1` tries once more a trial start that doesn't finish in a minute.
- A release waits on GitHub's `windows-11-arm` runner, as it waits on `ubuntu-24.04-arm`.
- `scripts/package-desktop.mjs --arch=arm64` builds an ARM PC's release on an x64 PC, which can't
  run it.
