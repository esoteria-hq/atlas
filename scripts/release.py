"""Builds a server release from the committed tree: dist/atlas-<commit>.tar.gz, stamped RELEASE.

Holds what the server runs (engine, config, lockfile, server infra, runtime skills), what it hands
each cloud computer as it boots (the cloud computer's service and provisioning), the website's
build under `web/` (`bun run web:build`, which the gateway serves) and the Canvas compiler under
`canvas/` (its script, the kit's sources it checks against, the desktop's pinned TypeScript and
React types, and the kit's runtime a shared Canvas's page carries;
docs/adr/2026-10-31-canvases-compile-on-the-server.md), never the desktop app, tests or docs.
Refuses uncommitted changes to what ships, the desktop's sources too when it builds the website:
the server runs only git's code. `--no-website` leaves the website and the compiler out (the CI
server job, which never serves them).
"""

import io
import re
import subprocess
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHIPPED = [
    "atlas",
    "config",
    "infra/cloud-computer",
    "cloud_computer",
    "skills",
    ".python-version",
    "pyproject.toml",
    "uv.lock",
]
# Within what ships, left out all the same.
LEFT_OUT = [":(exclude)cloud_computer/tests"]


def build(
    root: Path, website: Path | None = None, canvas: list[tuple[Path, str]] | None = None
) -> Path:
    """The release archive for `root`'s HEAD, with `website`'s files (a website build) under
    `web/` and `canvas`'s (`canvas_compiler`) at theirs; exits when what ships, or the desktop
    they were made from, has uncommitted changes."""
    checked = [*SHIPPED, *(["desktop"] if website or canvas else [])]
    if _git(root, "status", "--porcelain", "--", *checked).strip():
        sys.exit("release: commit or stash your changes first; a release is the committed tree")
    commit = _git(root, "rev-parse", "HEAD").strip()
    name = f"atlas-{commit[:12]}"
    archive = subprocess.run(
        ["git", "archive", "--format=tar", f"--prefix={name}/", "HEAD", *SHIPPED, *LEFT_OUT],
        cwd=root,
        capture_output=True,
        check=True,
    ).stdout
    out = root / "dist" / f"{name}.tar.gz"
    out.parent.mkdir(exist_ok=True)
    with (
        tarfile.open(fileobj=io.BytesIO(archive)) as tree,
        tarfile.open(out, "w:gz") as release,
    ):
        for member in tree.getmembers():
            release.addfile(member, tree.extractfile(member) if member.isfile() else None)
        if website is not None:
            for path in sorted(p for p in website.rglob("*") if p.is_file()):
                release.add(path, f"{name}/web/{path.relative_to(website).as_posix()}")
        for path, at in canvas or []:
            release.add(path, f"{name}/{at}")
        stamp = f"{commit}\n".encode()
        info = tarfile.TarInfo(f"{name}/RELEASE")
        info.size, info.mtime, info.mode = len(stamp), int(time.time()), 0o644
        release.addfile(info, io.BytesIO(stamp))
    return out


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=True
    ).stdout


# What of TypeScript the compiler runs: its compiler and the libraries' declarations, not its
# language server, typings installer, command line or messages in other languages.
_TYPESCRIPT = re.compile(r"(package\.json|LICENSE\.txt|lib/typescript\.js|lib/lib\.[\w.]+\.d\.ts)$")


def canvas_compiler(root: Path) -> list[tuple[Path, str]]:
    """The Canvas compiler's files and where a release keeps them: `canvas/compile.mjs`, the kit
    beside it (`canvas/kit`), and in `canvas/node_modules` the TypeScript and React types the
    desktop's lockfile installed (`bun install` has run, as for the website)."""
    desktop = root / "desktop"
    modules = desktop / "node_modules"
    files = [(desktop / "canvas" / "compile.mjs", "canvas/compile.mjs")]
    # The kit's runtime a shared Canvas's page carries (atlas/api/canvas_pages.py), built with
    # the website.
    runtime = desktop / "out" / "canvas" / "runtime.js"
    if runtime.is_file():
        files.append((runtime, "canvas/runtime.js"))
    files += [
        (path, f"canvas/kit/{path.name}")
        for path in sorted((desktop / "src" / "canvas" / "kit").glob("*.ts*"))
    ]
    for package in ("typescript", "@types/react", "csstype"):
        for path in sorted(p for p in (modules / package).rglob("*") if p.is_file()):
            inside = path.relative_to(modules / package).as_posix()
            if package != "typescript" or _TYPESCRIPT.fullmatch(inside):
                files.append((path, f"canvas/node_modules/{package}/{inside}"))
    return files


def build_website(root: Path) -> Path:
    """The website, built from the desktop's committed sources."""
    if _git(root, "status", "--porcelain", "--", "desktop").strip():
        sys.exit(
            "release: commit or stash the desktop's changes first; the website is built from it"
        )
    for script in ("web:build", "canvas:build"):
        subprocess.run(["bun", "run", "--cwd", "desktop", "--silent", script], cwd=root, check=True)
    return root / "desktop" / "web" / "dist"


if __name__ == "__main__":
    with_website = "--no-website" not in sys.argv[1:]
    print(build(ROOT, build_website(ROOT), canvas_compiler(ROOT)) if with_website else build(ROOT))
