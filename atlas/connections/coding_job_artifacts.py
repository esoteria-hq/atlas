"""A coding job's screenshots and recordings in its pull request, as Cursor's cloud agent puts its
artifacts in its own as cursor.com links: each one its report names, read from the cloud computer
by the server, kept as a file Atlas made in the job's chat (shown on no reply) and linked by a
share of it that ends in `file_shares.MOST_DAYS`, at the server's public address, which GitHub
shows the picture from. The pull request is the user's launch's, so its links need no card, as the
pull request needs none; the user sees and revokes each on its file's Share. GitHub's key stays on
the server and nothing is pushed for them: the Work branch keeps only the job's work."""

import hashlib
import sqlite3
from pathlib import PurePosixPath

from atlas import config
from atlas.model_relay_route import public_url_of
from atlas.sign_in_return import SHARE_PREFIX
from atlas.store import file_shares, published_files, tasks
from atlas.store.coding_jobs import Job

# How a pull request shows each kind: a picture inline, anything else as a link.
_PICTURES = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp"})


def kept(
    database: sqlite3.Connection, job: Job, found: list[tuple[str, bytes]], *, now: float
) -> list[published_files.PublishedFile]:
    """Each of `found` (its path on the cloud computer and its bytes) kept as a file Atlas made in
    the job's chat, shown on no reply: its card's tiles and chips show it from there, as Grok
    Bot's card shows its box copies. None when the job's task is gone; one too big to keep is
    left out. Keeping the same bytes again gives the same file."""
    task = tasks.find(database, job.task_id)
    if task is None:
        return []
    files: list[published_files.PublishedFile] = []
    for path, content in found:
        try:
            files.append(
                published_files.publish(
                    database,
                    task_id=task.id,
                    session_id=task.session_id,
                    name=PurePosixPath(path).name,
                    content=content,
                    digest=hashlib.sha256(content).hexdigest(),
                    now=now,
                    source_path=path,
                    on_a_reply=False,
                )
            )
        except ValueError:
            continue
    return files


def linked(
    database: sqlite3.Connection,
    job: Job,
    found: list[tuple[str, bytes]],
    *,
    relay: str | None,
    now: float,
) -> list[tuple[str, str]]:
    """Each of `found` (its path on the cloud computer and its bytes) by its name and the link
    GitHub reaches it at (`kept` first); none when the server has no public address (`relay`,
    the job's model relay's, built on it) or the job's task is gone. Running again links the same
    files by the same links."""
    public = public_url_of(relay) if relay else None
    if public is None:
        return []
    links: list[tuple[str, str]] = []
    for each in kept(database, job, found, now=now):
        target = file_shares.target_of(database, each.id)
        share = next(
            (s for s in file_shares.of(database, target) if s.kind == "link" and s.opens_at(now)),
            None,
        ) or file_shares.make(
            database,
            config.profile_name(),
            target,
            people=[],
            expires_in_days=file_shares.MOST_DAYS,
            now=now,
        )
        links.append((each.name, f"{public}{SHARE_PREFIX}{share.token}?download=1"))
    database.commit()
    return links


def described(links: list[tuple[str, str]]) -> str:
    """The pull request's lines for `links`: a picture shown, a recording linked."""
    if not links:
        return ""
    lines = [
        f"![{name}]({url})"
        if PurePosixPath(name).suffix.lower() in _PICTURES
        else f"[{name}]({url})"
        for name, url in links
    ]
    return "\n\n### Screenshots and recordings\n\n" + "\n\n".join(lines)
