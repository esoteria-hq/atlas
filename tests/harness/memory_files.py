"""The user's memory files, written into a test's Atlas home."""

from pathlib import Path


def remember(home: Path, user: str | None = None, memory: str | None = None) -> None:
    (home / "memories").mkdir(exist_ok=True)
    for name, text in (("USER.md", user), ("MEMORY.md", memory)):
        if text is not None:
            (home / "memories" / name).write_text(text)
