"""The commands that install the user's own Claude Code or Codex on the engine's computer and sign
each in there with no browser, for an app on another computer to show
(docs/adr/2026-12-05-a-plan-for-atlas-on-another-computer-is-set-up-there.md). Each install is
what the desktop runs on its own computer (desktop/src/main/self-hosting/plan-installs.ts): the
vendor's build at the version Atlas pins, checked against its SHA-256 before anything of it runs,
then put in ~/.local/bin, where the engine looks. On a PC it is PowerShell, elsewhere a POSIX
shell. Codex on a Mac or Linux goes through its own installer at the pinned version, which checks
its download against that release's digest and puts Codex on the user's PATH. Each command fails
as a whole when any step does, removing its download, so a script running it stops. The pins are
the desktop's; its test holds the two equal."""

import platform
import shlex
import sys
from pathlib import Path

from atlas.harness import codex_program
from atlas.store.model_keys import SubscriptionName

CLAUDE_VERSION = "2.1.332"
# From the release's manifest, downloads.claude.ai/claude-code-releases/2.1.332/manifest.json.
CLAUDE_SUMS = {
    "darwin-arm64": "5b8214f8f082f3187420b27b4063b9b4f4d9412cd66ea436d6d1966ad582700f",
    "darwin-x64": "3ceb285194091d45b150561ac5d58ab5a58cddcdc6d086f883039a652c037cfa",
    "linux-x64": "a2df1f41bb00250992926420d0063f89b127cb81abdd284dbefb80c50ff1d026",
    "linux-arm64": "50c305fcb8912851ce774429131d94ed6f84edbe3d8d0ed7a59dade5d893acc0",
    "win32-x64": "e6652f9170a07df45f1db3e0520f1df0f7b385181ff74f70f49398a67b5fd320",
    "win32-arm64": "3e5f5a60279364592f2be7b35a7812f8474e5c8ac809203ceb0a4b12bcd02f32",
}
# Codex's Windows builds at `codex_program.KNOWN_GOOD`, with their GitHub release's own digests.
CODEX_WINDOWS_SUMS = {
    "win32-x64": "95400b6b3f43f32ebdef9f02b444cc3fe7a9a16d10ce7db1dd8df7a7f5d584a4",
    "win32-arm64": "40e175b2f2e5e5ec53ca233f79d3635e6a6bbd411a3a078a5292d64481f2d522",
}
_CODEX_WINDOWS_TARGETS = {
    "win32-x64": "x86_64-pc-windows-msvc.exe",
    "win32-arm64": "aarch64-pc-windows-msvc.exe",
}
_ARCHES = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}
_SIGN_IN = {"claude": "setup-token", "chatgpt": "login --device-auth"}
_COMMAND = {"claude": "claude", "chatgpt": "codex"}


def computer() -> str:
    """The engine's computer as Node names it, `<platform>-<arch>`: the desktop's keys."""
    arch = platform.machine().lower()
    return f"{sys.platform}-{_ARCHES.get(arch, arch)}"


def install(name: SubscriptionName, on: str) -> str:
    """The command that installs `name`'s program, at its pinned version, on computer `on`."""
    windows = on.startswith("win32")
    if name == "chatgpt":
        target = _CODEX_WINDOWS_TARGETS.get(on)
        if not windows or target is None:
            return _posix(
                "https://chatgpt.com/codex/install.sh",
                f'sh "$f" --release {codex_program.KNOWN_GOOD}',
            )
        url = (
            f"https://github.com/openai/codex/releases/download/rust-v{codex_program.KNOWN_GOOD}/"
            f"codex-{target}.tar.gz"
        )
        then = (
            "tar -xzf $f -C $d; $b = Join-Path $HOME '.local\\bin';"
            " New-Item -ItemType Directory -Force $b | Out-Null;"
            f" Copy-Item -Force (Join-Path $d 'codex-{target}') (Join-Path $b 'codex.exe')"
        )
        return _powershell("codex.tar.gz", url, CODEX_WINDOWS_SUMS[on], then)
    base = f"https://downloads.claude.ai/claude-code-releases/{CLAUDE_VERSION}/{on}"
    sha256 = CLAUDE_SUMS.get(on)
    if sha256 is None:
        # No build of the desktop's for this computer: Anthropic's installer, at the version.
        return _posix("https://claude.ai/install.sh", f'bash "$f" {CLAUDE_VERSION}')
    if windows:
        # A program's failing exit code doesn't stop PowerShell, so it is made an error.
        return _powershell(
            "claude.exe",
            f"{base}/claude.exe",
            sha256,
            f"& $f install {CLAUDE_VERSION}; if ($LASTEXITCODE) {{ throw \"Claude Code's install"
            ' exited with $LASTEXITCODE." }',
        )
    check = "shasum -a 256 -c" if on.startswith("darwin") else "sha256sum -c"
    return _posix(
        f"{base}/claude",
        f'echo "{sha256}  $f" | {check} && chmod +x "$f" && "$f" install {CLAUDE_VERSION}',
    )


def sign_in(name: SubscriptionName, found: Path | None, on: str) -> str:
    """The command that signs `name`'s program in on computer `on` with no browser there: the
    program where the engine `found` it, else where `install` puts it. Neither installer puts it
    on the PATH of the shell it ran in."""
    args = _SIGN_IN[name]
    if on.startswith("win32"):
        if found is None:
            return f'& "$HOME\\.local\\bin\\{_COMMAND[name]}.exe" {args}'
        quoted = str(found).replace("'", "''")
        return f"& '{quoted}' {args}"
    program = shlex.quote(str(found)) if found else f"~/.local/bin/{_COMMAND[name]}"
    return f"{program} {args}"


def _posix(url: str, then: str) -> str:
    """A POSIX shell line that downloads `url` to a temporary file ($f), runs `then` only when
    the download succeeded, removes the file and ends with the status of the two. The subshell
    keeps the `exit` from closing the shell it was pasted into."""
    return f'(f=$(mktemp) || exit; curl -fsSL -o "$f" {url} && {then}; s=$?; rm -f "$f"; exit $s)'


def _powershell(file: str, url: str, sha256: str, then: str) -> str:
    """PowerShell that downloads `url` into a fresh folder as `file` ($f), runs `then` there ($d)
    only when it matches `sha256`, and removes the folder."""
    return (
        "& { $ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue';"
        " $d = Join-Path $env:TEMP ([guid]::NewGuid()); New-Item -ItemType Directory $d | Out-Null;"
        f" try {{ $f = Join-Path $d '{file}'; Invoke-WebRequest -UseBasicParsing -OutFile $f"
        f" -Uri '{url}';"
        f" if ((Get-FileHash $f -Algorithm SHA256).Hash -ne '{sha256}')"
        " { throw 'The download did not match its pinned SHA-256.' };"
        f" {then} }}"
        " finally { Remove-Item -Recurse -Force $d -ErrorAction SilentlyContinue } }"
    )
