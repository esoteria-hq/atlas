"""The files git reads to say which commit the Rolodex's folder is at."""

from pathlib import Path

type Stat = tuple[int, int, int] | None


def read_for_head(folder: Path) -> tuple[Stat, Stat, Stat] | None:
    """The files `git rev-parse HEAD` reads, as they stand; None when HEAD names no branch here.

    Taken before git runs, so a commit landing meanwhile makes the next ask run git again."""
    dot_git = folder / ".git"
    try:
        named_at = _stat(dot_git / "HEAD")
        named = (dot_git / "HEAD").read_text(encoding="utf-8")
        if named_at is None or not named.startswith("ref: refs/"):
            return None
        branch = _stat(dot_git / named.removeprefix("ref: ").strip())
        return named_at, branch, _stat(dot_git / "packed-refs")
    except (OSError, UnicodeDecodeError):
        return None


def _stat(file: Path) -> Stat:
    try:
        at = file.stat()
    except FileNotFoundError:
        return None
    return at.st_ino, at.st_mtime_ns, at.st_size
