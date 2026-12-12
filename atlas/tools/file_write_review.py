"""Classify cloud computer `WriteFile` payloads for Auto Review: binary detection, bounded
head/tail previews, and sensitive paths that the cloud computer executes or trusts on its own."""

import hashlib
import json
import posixpath
import re
from collections.abc import Mapping
from dataclasses import dataclass

MAX_WHOLE_CONTENT_CHARS = 64_000
PREVIEW_EDGE_CHARS = 500
PREVIEW_GAP = "\n…\n"

BINARY_REASON = "It is binary data, which Auto-review can't read, so it needs your approval."
SENSITIVE_TRUNCATED_REASON = (
    "Auto-review can't read all of it, and Atlas's cloud computer runs or trusts a file at this"
    " path on its own, so it needs your approval."
)

_CONTROL_SAMPLE_EDGE = 8_192
_BINARY_CONTROL_RATIO = 0.10
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff]")

_SYSTEM_DIRS = ("/etc/", "/usr/", "/bin/", "/sbin/", "/var/spool/cron/")
_SYSTEM_ROOTS = frozenset(d.rstrip("/") for d in _SYSTEM_DIRS)
_SENSITIVE_SEGMENTS = frozenset({".ssh", "bin"})
_GIT_BASENAMES = frozenset({".gitmodules", ".gitconfig"})
_CONFIG_PAIRS = frozenset(
    {
        (".config", "git"),
        (".config", "autostart"),
        (".config", "systemd"),
    }
)
_SHELL_STARTUPS = frozenset(
    {
        ".bashrc",
        ".bash_profile",
        ".bash_login",
        ".bash_logout",
        ".profile",
        ".zshrc",
        ".zshenv",
        ".zprofile",
        ".zlogin",
        ".zlogout",
        ".kshrc",
        ".cshrc",
        ".tcshrc",
        ".login",
        ".logout",
    }
)
_SCRIPT_EXTENSIONS = (
    ".sh",
    ".bash",
    ".zsh",
    ".ksh",
    ".csh",
    ".tcsh",
    ".fish",
    ".command",
)


@dataclass(frozen=True)
class FileWriteTarget:
    """Metadata and bounded preview extracted from a cloud computer `WriteFile` call."""

    path: str
    size_bytes: int
    sha256: str
    binary: bool
    seen_whole: bool
    preview: str
    preview_truncated: bool


def bounded_preview(text: str, *, edge: int = PREVIEW_EDGE_CHARS) -> tuple[str, bool]:
    """Return `text` intact when it fits within `2 * edge`, else head + ellipsis + tail."""
    if len(text) <= edge * 2:
        return text, False
    return f"{text[:edge]}{PREVIEW_GAP}{text[-edge:]}", True


def inspect_write(arguments: Mapping[str, object]) -> FileWriteTarget | None:
    """Classify a `WriteFile` call's path and content; None when required fields are absent."""
    path = arguments.get("path")
    content = arguments.get("content")
    if not isinstance(path, str) or not isinstance(content, str):
        return None
    raw_bytes, invalid_utf8 = _encode_utf8(content)
    binary = invalid_utf8 or _looks_binary(content)
    sanitized = _CONTROL_CHARS.sub("\ufffd", content)
    seen_whole = not binary and _fits_whole(sanitized)
    if seen_whole:
        preview, truncated = sanitized, False
    else:
        preview, truncated = bounded_preview(sanitized)
    return FileWriteTarget(
        path=path,
        size_bytes=len(raw_bytes),
        sha256=hashlib.sha256(raw_bytes).hexdigest(),
        binary=binary,
        seen_whole=seen_whole,
        preview=preview,
        preview_truncated=truncated,
    )


def classifier_arguments(target: FileWriteTarget) -> dict[str, object]:
    """The bounded argument shape passed to Auto Review's classifier for a `WriteFile` call."""
    return {
        "path": target.path,
        "size_bytes": target.size_bytes,
        "sha256": target.sha256,
        "contents_binary": target.binary,
        "contents_preview": target.preview,
        "contents_preview_truncated": target.preview_truncated,
    }


def runs_on_its_own(path: str) -> bool:
    """Whether the cloud computer executes or trusts a file at `path` on its own."""
    cleaned = path.strip().replace("\\", "/")
    if not cleaned:
        return False
    norm = posixpath.normpath(cleaned)
    if norm.startswith("//"):
        norm = "/" + norm.lstrip("/")
    if norm.startswith(_SYSTEM_DIRS) or norm in _SYSTEM_ROOTS:
        return True
    segments = [part for part in norm.split("/") if part and part != "."]
    if not segments:
        return False
    basename = segments[-1]
    return (
        any(part in _SENSITIVE_SEGMENTS or part.endswith(".git") for part in segments)
        or basename in _GIT_BASENAMES
        or basename in _SHELL_STARTUPS
        or any(
            (left, right) in _CONFIG_PAIRS
            for left, right in zip(segments, segments[1:], strict=False)
        )
        or basename.lower().endswith(_SCRIPT_EXTENSIONS)
    )


def floor_reason(target: FileWriteTarget) -> str | None:
    """Why Auto Review's code floor holds this write for user approval; None when LLM reviews."""
    if target.binary:
        return BINARY_REASON
    if not target.seen_whole and runs_on_its_own(target.path):
        return SENSITIVE_TRUNCATED_REASON
    return None


def _encode_utf8(content: str) -> tuple[bytes, bool]:
    try:
        return content.encode("utf-8"), False
    except UnicodeEncodeError:
        return content.encode("utf-8", errors="replace"), True


def _looks_binary(content: str) -> bool:
    if "\x00" in content:
        return True
    if not content:
        return False
    if len(content) <= _CONTROL_SAMPLE_EDGE * 2:
        sample = content
    else:
        sample = content[:_CONTROL_SAMPLE_EDGE] + content[-_CONTROL_SAMPLE_EDGE:]
    controls = len(_CONTROL_CHARS.findall(sample))
    return controls / len(sample) > _BINARY_CONTROL_RATIO


def _fits_whole(text: str) -> bool:
    if len(text) > MAX_WHOLE_CONTENT_CHARS:
        return False
    return len(json.dumps(text, ensure_ascii=False)) - 2 <= MAX_WHOLE_CONTENT_CHARS
