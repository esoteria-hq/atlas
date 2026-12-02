"""The files a coding job is handed and the files it leaves for Atlas, in the home folder.

Handed (Grok Bot's CloudAgent `images` and `files`): files already in the home folder, checked
against Grok Bot's limits (25 MB each, a video 15 MB, 46 MB on one launch or reply; documents and
text only, images as images; .env-style files refused) before anything is copied, then copied into
the job's repository under `uploads/`, which the repository's git is told to leave out, and listed
in the prompt; an image is also shown to the coding agent as one (an OpenCode file part).

Left: its full transcript, Grok Bot's dump (`~/coding-jobs/<job id>.transcript.jsonl`), one
message per line, oldest first, with its words, its reasoning and each tool the coding agent ran
with what it was given and what came back; the final report is the last line. And its artifacts,
Grok Bot's cloud agent's: the screenshots and recordings it saved in the repository's
`atlas-artifacts/` (left out of commits as `uploads/` is) that its summary names (`artifacts`),
which the engine shows the user and links in the job's pull request.

Written by the service through folders opened without following a link, as the file routes
write."""

import json
import os
import secrets
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from cloud_computer.files import FileRefusal, Files, NoSuchFile, opened_folder

# The home folder's folder a job's files are kept in, beside its repository.
FOLDER = "coding-jobs"
# Where in its repository a job's attachments are put, and where it saves what it shows Atlas.
UPLOADS = "uploads"
ARTIFACTS = "atlas-artifacts"
# The most artifacts a receipt carries (.scratch/coding-agents/round-2.md, decision 8).
MOST_ARTIFACTS = 12
# Grok Bot's limits on attachments: each, a video, and all of one launch or reply together.
EACH_BYTES = 25_000_000
VIDEO_BYTES = 15_000_000
CALL_BYTES = 46_000_000
_IMAGES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}
_VIDEOS = frozenset({".mp4", ".mov", ".webm", ".m4v", ".mkv", ".avi"})
# Documents taken whatever their bytes; any other file only when it is text.
_DOCUMENTS = frozenset(
    {
        *(".pdf", ".txt", ".md", ".csv", ".tsv", ".json", ".yaml", ".yml", ".xml", ".html"),
        *(".zip", ".tar", ".gz", ".tgz", ".docx", ".xlsx", ".pptx", ".log", ".patch", ".diff"),
        *_IMAGES,
    }
)
# The most of any one text a transcript line keeps.
_MOST_CHARS = 20_000
_NOT_FOLLOWED = os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)


@dataclass(frozen=True)
class Attachment:
    """A file checked to hand over: its name, its bytes, and its type when it is shown as an
    image."""

    name: str
    content: bytes
    image: str | None


@dataclass(frozen=True)
class Delivered:
    """An attachment in the job's repository: its path there, its full path, and its type when it
    is shown as an image."""

    path: str
    full: Path
    image: str | None


def checked(files: Files, images: list[str], others: list[str]) -> list[Attachment]:
    """The attachments `images` and `others` name (home folder paths, `~/…`, full or file://),
    each read and checked; FileRefusal saying why for the first that breaks a limit."""
    attached = [_checked(files, path, image=True) for path in images]
    attached += [_checked(files, path, image=False) for path in others]
    if sum(len(each.content) for each in attached) > CALL_BYTES:
        raise FileRefusal(
            "These attachments are over 46 MB together: hand the rest over in a follow-up."
        )
    return attached


def deliver(home: Path, repository: Path, attached: list[Attachment]) -> list[Delivered]:
    """Copy the attachments into the repository's `uploads/`, never over a file there, and tell
    its git to leave that folder and `atlas-artifacts/` out of commits."""
    parts = repository.relative_to(home).parts
    with suppress(FileRefusal, OSError):
        _leave_out(home, (*parts, ".git", "info"))
    if not attached:
        return []
    refused = NoSuchFile(f"{repository} has no {UPLOADS} folder Atlas can write in.")
    delivered: list[Delivered] = []
    with opened_folder(home, (*parts, UPLOADS), refused, make=True) as folder:
        for each in attached:
            name = _new_file(folder, each.name, each.content)
            delivered.append(
                Delivered(f"{UPLOADS}/{name}", repository / UPLOADS / name, each.image)
            )
    return delivered


@dataclass(frozen=True)
class Saved:
    """A screenshot or recording the coding agent saved: its home folder path (`~/…`), whether
    it is an image or a video, and its size."""

    path: str
    kind: str
    bytes: int


def artifacts(home: Path, repository: Path, summary: str | None) -> list[Saved]:
    """The screenshots and recordings in the repository's `atlas-artifacts/`, each within Grok
    Bot's limit for an attachment, the first `MOST_ARTIFACTS` by name: those `summary` names, or
    all saved so far without one."""
    folder = repository / ARTIFACTS
    if folder.is_symlink() or not folder.is_dir():
        return []
    named: list[Saved] = []
    for each in sorted(folder.iterdir()):
        suffix = each.suffix.lower()
        if summary is not None and each.name not in summary:
            continue
        if (suffix not in _IMAGES and suffix not in _VIDEOS) or each.is_symlink():
            continue
        if not each.is_file():
            continue
        size = each.stat().st_size
        if size > (VIDEO_BYTES if suffix in _VIDEOS else EACH_BYTES):
            continue
        kind = "video" if suffix in _VIDEOS else "image"
        named.append(Saved(f"~/{each.relative_to(home).as_posix()}", kind, size))
    return named[:MOST_ARTIFACTS]


def told(text: str, delivered: list[Delivered]) -> str:
    """`text` with the attachments it came with listed for the coding agent."""
    if not delivered:
        return text
    listed = "\n".join(
        f"- {each.path}" + (" (an image, shown to you with this message)" if each.image else "")
        for each in delivered
    )
    return (
        f"{text}\n\nAttached for this, in the repository's {UPLOADS}/ folder (git leaves it out"
        f" of your commits):\n{listed}"
    )


def shown(delivered: list[Delivered]) -> list[dict[str, Any]]:
    """The images among them as OpenCode's prompt files, read from their copies."""
    return [{"uri": each.full.as_uri(), "name": each.full.name} for each in delivered if each.image]


def _checked(files: Files, path: str, *, image: bool) -> Attachment:
    named = path.removeprefix("file://")
    name = PurePosixPath(named).name
    if name == ".env" or name.startswith(".env.") or name.endswith(".env") or name == ".envrc":
        raise FileRefusal(
            f"{name} is a .env-style file, which usually holds secrets, so it isn't handed to a"
            " coding job."
        )
    content = files.artifact(named).content
    suffix = PurePosixPath(name).suffix.lower()
    if image and suffix not in _IMAGES:
        raise FileRefusal(
            f"{name} isn't an image Atlas shows (png, jpeg, gif, webp): pass it in files."
        )
    if len(content) > (VIDEO_BYTES if suffix in _VIDEOS else EACH_BYTES):
        limit = "15 MB for a video" if suffix in _VIDEOS else "25 MB"
        raise FileRefusal(f"{name} is over {limit}, the most one attachment may be.")
    if suffix not in _DOCUMENTS and suffix not in _VIDEOS and not _text(content):
        raise FileRefusal(
            f"{name} is a binary file of a kind a coding job isn't handed: give it a document,"
            " a text file, an image or a video."
        )
    return Attachment(name, content, _IMAGES[suffix] if image else None)


def _text(content: bytes) -> bool:
    if b"\0" in content:
        return False
    try:
        content.decode()
    except UnicodeDecodeError:
        return False
    return True


def _new_file(folder: int, name: str, content: bytes) -> str:
    """`content` as a new file in `folder`, named `name` or, when that is taken, `name-2` on."""
    stem, suffix = PurePosixPath(name).stem, PurePosixPath(name).suffix
    for number in range(1, 1000):
        chosen = name if number == 1 else f"{stem}-{number}{suffix}"
        try:
            fd = os.open(
                chosen, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOT_FOLLOWED, 0o660, dir_fd=folder
            )
        except FileExistsError:
            continue
        with os.fdopen(fd, "wb") as file:
            file.write(content)
        return chosen
    raise FileRefusal(f"{UPLOADS}/ already holds too many files named like {name}.")


def _leave_out(home: Path, info: tuple[str, ...]) -> None:
    """Have the repository's git leave `uploads/` and `atlas-artifacts/` out
    (`.git/info/exclude`)."""
    refused = NoSuchFile("The repository's git folder can't be opened.")
    with opened_folder(home, info, refused, make=True) as folder:
        fd = os.open(
            "exclude", os.O_RDWR | os.O_CREAT | os.O_APPEND | _NOT_FOLLOWED, 0o660, dir_fd=folder
        )
        with os.fdopen(fd, "r+") as file:
            there = file.read().splitlines()
            for line in (f"/{UPLOADS}/", f"/{ARTIFACTS}/"):
                if line not in there:
                    file.write(f"\n{line}\n")


def transcript_path(job_id: str) -> str:
    """Where the job's transcript is, as Atlas names it."""
    return f"~/{FOLDER}/{job_id}.transcript.jsonl"


def with_temporary_folder(job_id: str, command: str) -> str:
    """`command` with the job's temporary files kept beside its others
    (`~/coding-jobs/<job id>.tmp`, made first), not the sandbox's /tmp: OpenCode tells its model
    to prefer `$TMPDIR/opencode` over /tmp, so the paths a job prints and shows are its own
    folder's. The job id is the contract's, letters, digits, dots, dashes and underscores."""
    temporary = f'"$HOME/{FOLDER}/{job_id}.tmp"'
    return f"mkdir -p {temporary} && export TMPDIR={temporary} && {command}"


def write_transcript(home: Path, job_id: str, messages: list[dict[str, Any]]) -> int:
    """Write the job's transcript from OpenCode's messages; its size in bytes."""
    text = "".join(json.dumps(_line(message), ensure_ascii=False) + "\n" for message in messages)
    data = text.encode()
    refused = NoSuchFile(f"~/{FOLDER} isn't a folder Atlas can write in.")
    with opened_folder(home, (FOLDER,), refused, make=True) as folder:
        _replace_at(folder, f"{job_id}.transcript.jsonl", data)
    return len(data)


def _line(message: dict[str, Any]) -> dict[str, Any]:
    info: dict[str, Any] = message.get("info", {})
    parts: list[dict[str, Any]] = message.get("parts", [])
    line: dict[str, Any] = {
        "role": "user" if info.get("role") == "user" else "assistant",
        "text": _joined(parts, "text"),
    }
    if reasoning := _joined(parts, "reasoning"):
        line["reasoning"] = reasoning
    tools = [_tool(part) for part in parts if part.get("type") == "tool"]
    if tools:
        line["tools"] = tools
    if files := [str(part.get("filename") or "") for part in parts if part.get("type") == "file"]:
        line["files"] = files
    if error := info.get("error"):
        line["error"] = _clipped(str(error.get("data", {}).get("message") or error.get("name")))
    return line


def _tool(part: dict[str, Any]) -> dict[str, Any]:
    state: dict[str, Any] = part.get("state", {})
    shown: dict[str, Any] = {
        "tool": str(part.get("tool", "")),
        "status": str(state.get("status", "")),
        "title": _clipped(str(state.get("title") or "")),
    }
    if "input" in state:
        shown["input"] = _clipped(json.dumps(state["input"], ensure_ascii=False))
    if "output" in state:
        shown["output"] = _clipped(str(state["output"]))
    if "error" in state:
        shown["error"] = _clipped(str(state["error"]))
    return shown


def _joined(parts: list[dict[str, Any]], kind: str) -> str:
    said = "\n".join(str(part.get("text", "")) for part in parts if part.get("type") == kind)
    return _clipped(said.strip())


def _clipped(text: str) -> str:
    return text if len(text) <= _MOST_CHARS else text[:_MOST_CHARS] + " […]"


def _replace_at(folder: int, name: str, data: bytes) -> None:
    """`data` as `name` in `folder`, through a new file nobody could have made first, renamed
    over it."""
    staged = f".atlas-{secrets.token_hex(8)}"
    fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOT_FOLLOWED, 0o660, dir_fd=folder)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(data)
        os.replace(staged, name, src_dir_fd=folder, dst_dir_fd=folder)
    except BaseException:
        with suppress(FileNotFoundError):
            os.unlink(staged, dir_fd=folder)
        raise
