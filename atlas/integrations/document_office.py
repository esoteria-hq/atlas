"""Headless office conversion, genuine recalculation and bounded rendered-page previews."""

import base64
import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from atlas import paths, process_families
from atlas.integrations.pptx_qa import (
    PptxQaReport,
    export_companion_pdf,
    lint_and_fix_pptx_bytes,
    lint_pptx,
    versioned_filename,
)

__all__ = [
    "PptxQaReport",
    "PptxWriteOptions",
    "PptxWriteResult",
    "convert",
    "export_companion_pdf",
    "render",
    "versioned_filename",
    "write_pptx_deck",
]

# Macros never run: every conversion's profile holds the highest macro security.
_SETTINGS = (
    '<oor:items xmlns:oor="http://openoffice.org/2001/registry">'
    '<item oor:path="/org.openoffice.Office.Common/Security/Scripting">'
    '<prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop>'
    "</item></oor:items>"
)
# Whose kept profile it is, where users share one temporary folder. On Windows each user's own
# (%LOCALAPPDATA%\Temp) is closed to the others.
_USER = "" if sys.platform == "win32" else f"{os.getuid()}-"


_MAC_SOFFICE = Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")


def _find_office(office: str | None) -> str | None:
    if office:
        return office
    if found := shutil.which("libreoffice") or shutil.which("soffice"):
        return found
    if sys.platform == "darwin" and _MAC_SOFFICE.is_file():
        return str(_MAC_SOFFICE)
    return None


def convert(source: Path, suffix: str, root: Path, *, office: str | None = None) -> Path:
    """`source` converted to `suffix` in `root` by `office`, the LibreOffice program; by default
    the one on this process's PATH, which in a worker is the engine's program path."""
    executable = _find_office(office)
    if not executable:
        raise ValueError("LibreOffice is unavailable for conversion or recalculation.")
    destination = Path(tempfile.mkdtemp(prefix="converted-" + suffix, dir=root))
    profile = destination / "profile"
    started = _started_profile(executable)
    if started is not None:
        shutil.copytree(started, profile, symlinks=True)
    else:
        (profile / "user").mkdir(parents=True)
    (profile / "user" / "registrymodifications.xcu").write_text(_SETTINGS, encoding="utf-8")
    if not _run(executable, profile, source, suffix, destination):
        raise ValueError("Office conversion did not produce the requested file.")
    return destination / (source.stem + "." + suffix)


def _run(executable: str, profile: Path, source: Path, suffix: str, destination: Path) -> bool:
    result = process_families.run(
        [
            executable,
            "-env:UserInstallation=" + profile.as_uri(),
            "--headless",
            "--convert-to",
            suffix,
            "--outdir",
            str(destination),
            str(source),
        ],
        timeout=40,
    )
    return not result.returncode and (destination / (source.stem + "." + suffix)).is_file()


def _started_profile(executable: str) -> Path | None:
    installed = os.stat(os.path.realpath(executable))
    key = f"{os.path.realpath(executable)}:{installed.st_size}:{installed.st_mtime_ns}"
    kept = Path(tempfile.gettempdir()) / (
        f"atlas-office-profile-{_USER}{hashlib.sha256(key.encode()).hexdigest()[:16]}"
    )
    if _only_ours(kept):
        return kept
    if os.path.lexists(kept):
        return None
    try:
        with tempfile.TemporaryDirectory(prefix=kept.name + "-", dir=kept.parent) as making:
            folder = Path(making)
            profile = folder / "profile"
            (profile / "user").mkdir(parents=True)
            (profile / "user" / "registrymodifications.xcu").write_text(_SETTINGS)
            (folder / "empty.txt").write_text("")
            if not _run(executable, profile, folder / "empty.txt", "pdf", folder):
                return None
            profile.chmod(0o700)
            # Another worker making it at the same time keeps the first one made.
            os.rename(profile, kept)
    except (OSError, subprocess.SubprocessError):
        pass
    return kept if _only_ours(kept) else None


def _only_ours(path: Path) -> bool:
    """A real folder of this user's that no one else may read or change, and this process can
    read: under UAC, one an administrator's process made is closed to the user's normal rights."""
    try:
        status = path.lstat()
        with os.scandir(path):
            pass
    except OSError:
        return False
    if sys.platform == "win32":
        reparse = status.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
        return stat.S_ISDIR(status.st_mode) and not reparse
    return (
        stat.S_ISDIR(status.st_mode) and status.st_uid == os.getuid() and not status.st_mode & 0o077
    )


def render(source: Path, root: Path, *, limit: int = 100) -> tuple[bytes, list[str]]:
    executable = shutil.which("pdftoppm", path=paths.PROGRAMS)
    if not executable:
        raise ValueError("Poppler is unavailable for rendered layout checks.")
    pdf = source if source.suffix == ".pdf" else convert(source, "pdf", root)
    from pypdf import PdfReader

    pages = len(PdfReader(pdf).pages)
    if pages > limit:
        raise ValueError("The file exceeds the rendered-page inspection limit.")
    prefix = root / "page"
    result = subprocess.run(
        [executable, "-jpeg", "-scale-to", "1200", str(pdf), str(prefix)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=30,
        check=False,
        env=paths.program_environment(),
    )
    if result.returncode:
        raise ValueError("Page rendering failed.")
    images = sorted(root.glob("page-*.jpg"), key=lambda p: int(p.stem.rsplit("-", 1)[1]))
    if len(images) != pages or sum(p.stat().st_size for p in images) > 8 * 1024 * 1024:
        raise ValueError("Page rendering was incomplete or too large.")
    return pdf.read_bytes(), [base64.b64encode(p.read_bytes()).decode() for p in images]


@dataclass(frozen=True)
class PptxWriteOptions:
    """Controls `.pptx` post-build QA auto-fixing and optional companion PDF export."""

    auto_fix: bool = True
    companion_pdf: bool = False
    office: str | None = None


@dataclass(frozen=True)
class PptxWriteResult:
    """Outcome of writing a `.pptx` deck with versioned naming and post-build QA."""

    pptx_path: Path
    pdf_path: Path | None
    qa_report: PptxQaReport


def write_pptx_deck(
    content: bytes,
    directory: Path,
    name: str,
    *,
    options: PptxWriteOptions | None = None,
) -> PptxWriteResult:
    """Write a `.pptx` deck with versioned naming, bounded QA auto-fix, and optional PDF export."""
    opts = options or PptxWriteOptions()
    directory.mkdir(parents=True, exist_ok=True)
    existing = [entry.name for entry in directory.iterdir()]
    final_name = versioned_filename(name, existing)
    if opts.auto_fix:
        final_bytes, qa_report = lint_and_fix_pptx_bytes(content)
    else:
        final_bytes, qa_report = content, lint_pptx(content)
    pptx_path = directory / final_name
    pptx_path.write_bytes(final_bytes)
    pdf_path: Path | None = None
    if opts.companion_pdf:
        pdf_path = export_companion_pdf(pptx_path, office=_find_office(opts.office))
    return PptxWriteResult(pptx_path=pptx_path, pdf_path=pdf_path, qa_report=qa_report)
