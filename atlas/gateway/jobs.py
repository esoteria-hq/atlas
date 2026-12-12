"""The builder's job list, the waiting list and what's been told once, in the Accounts store
(docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md).

The gateway and profilectl queue jobs; the builder (`atlas.builder`), running as root, takes them
in order: build an Account's profile and cloud computer, lock it, unlock it, delete it, and
forget an Account that deleted itself. A kind of job is queued once per Account while one is
pending. The waiting list holds Accounts that came when the server was full, the oldest first.
"""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

type JobKind = Literal["build", "lock", "unlock", "delete", "forget"]


@dataclass(frozen=True)
class Job:
    id: int
    account: str
    kind: JobKind
    profile: str | None
    attempts: int
    queued_at: float


class Jobs:
    """On the Accounts store's connection (`atlas.gateway.accounts`)."""

    def __init__(self, db: sqlite3.Connection, now: Callable[[], float]) -> None:
        self._db = db
        self._now = now

    def queue(self, account_id: str, kind: JobKind) -> Job:
        """A `kind` job for the Account, or the one already pending."""
        pending = self.pending(account_id, kind)
        if pending is not None:
            return pending
        now = self._now()
        cursor = self._db.execute(
            "INSERT INTO jobs (account, kind, not_before, queued_at) VALUES (?, ?, ?, ?)",
            (account_id, kind, now, now),
        )
        made = self._job(cursor.lastrowid or 0)
        assert made is not None
        return made

    def pending(self, account_id: str, kind: JobKind | None = None) -> Job | None:
        """The Account's oldest job not yet finished or failed, of `kind` if given."""
        row = self._db.execute(
            "SELECT * FROM jobs WHERE account = ? AND finished_at IS NULL AND failed_at IS NULL"
            + (" AND kind = ?" if kind else "")
            + " ORDER BY id LIMIT 1",
            (account_id, kind) if kind else (account_id,),
        ).fetchone()
        return _job(row) if row else None

    def due(self) -> Job | None:
        """The oldest pending job whose wait is over."""
        row = self._db.execute(
            "SELECT * FROM jobs WHERE finished_at IS NULL AND failed_at IS NULL"
            " AND not_before <= ? ORDER BY id LIMIT 1",
            (self._now(),),
        ).fetchone()
        return _job(row) if row else None

    def name(self, job: Job, profile: str) -> Job:
        """The profile name a build makes, kept so a retry makes the same one."""
        self._db.execute("UPDATE jobs SET profile = ? WHERE id = ?", (profile, job.id))
        named = self._job(job.id)
        assert named is not None
        return named

    def retry(self, job: Job, after: float, error: str) -> None:
        self._db.execute(
            "UPDATE jobs SET attempts = attempts + 1, not_before = ?, error = ? WHERE id = ?",
            (self._now() + after, error, job.id),
        )

    def finish(self, job: Job) -> None:
        self._db.execute("UPDATE jobs SET finished_at = ? WHERE id = ?", (self._now(), job.id))

    def fail(self, job: Job, error: str) -> None:
        self._db.execute(
            "UPDATE jobs SET failed_at = ?, error = ?, attempts = attempts + 1 WHERE id = ?",
            (self._now(), error, job.id),
        )

    def last_failed_build(self, account_id: str) -> float | None:
        """When the Account's latest build was given up, None if none was."""
        row = self._db.execute(
            "SELECT max(failed_at) FROM jobs WHERE account = ? AND kind = 'build'", (account_id,)
        ).fetchone()
        return row[0]

    def names_taken(self) -> set[str]:
        """Every profile name a pending build has chosen."""
        rows = self._db.execute(
            "SELECT profile FROM jobs WHERE kind = 'build' AND profile IS NOT NULL"
            " AND finished_at IS NULL AND failed_at IS NULL"
        ).fetchall()
        return {row["profile"] for row in rows}

    def reps_held(self) -> int:
        """Profiles running on this server (built and not Locked) and builds pending: what the
        server's room is measured against."""
        running = self._db.execute(
            "SELECT count(*) FROM accounts WHERE profile IS NOT NULL AND locked_at IS NULL"
        ).fetchone()[0]
        building = self._db.execute(
            "SELECT count(*) FROM jobs JOIN accounts ON accounts.id = jobs.account"
            " WHERE jobs.kind IN ('build', 'unlock') AND jobs.finished_at IS NULL"
            " AND jobs.failed_at IS NULL AND (accounts.profile IS NULL"
            " OR accounts.locked_at IS NOT NULL)"
        ).fetchone()[0]
        return int(running) + int(building)

    def build_or_wait(self, account_id: str, most_reps: int, *, paid: bool = False) -> bool:
        """The Account's build queued while the server has room (True), else the Account on the
        waiting list; a build already pending stays. A `paid` Plan is built whatever the room: it
        was paid for when the server last had some, and nobody waits after paying."""
        if self.pending(account_id, "build") is not None:
            return True
        if self.reps_held() >= most_reps and not paid:
            self.wait(account_id)
            return False
        self.leave_waiting(account_id)
        self.queue(account_id, "build")
        return True

    def wait(self, account_id: str) -> None:
        """The Account joins the waiting list, keeping its place if it's on it."""
        self._db.execute(
            "INSERT INTO waiting (account, since) VALUES (?, ?) ON CONFLICT (account) DO NOTHING",
            (account_id, self._now()),
        )

    def leave_waiting(self, account_id: str) -> None:
        self._db.execute("DELETE FROM waiting WHERE account = ?", (account_id,))

    def waiting(self) -> list[str]:
        """The Accounts on the waiting list, the longest waiting first."""
        rows = self._db.execute("SELECT account FROM waiting ORDER BY since, account").fetchall()
        return [row["account"] for row in rows]

    def tell_once(self, key: str) -> bool:
        """Whether `key` hasn't been told yet; marked told."""
        cursor = self._db.execute(
            "INSERT INTO notices (key, told_at) VALUES (?, ?) ON CONFLICT (key) DO NOTHING",
            (key, self._now()),
        )
        return cursor.rowcount > 0

    def told(self, prefix: str) -> dict[str, float]:
        """Each key told that starts with `prefix`, and when it was told."""
        rows = self._db.execute(
            "SELECT key, told_at FROM notices WHERE substr(key, 1, length(?)) = ?", (prefix, prefix)
        ).fetchall()
        return {row["key"]: row["told_at"] for row in rows}

    def forget_told(self, key: str) -> None:
        """`key` may be told again (the server fell below a mark it had crossed)."""
        self._db.execute("DELETE FROM notices WHERE key = ?", (key,))

    def _job(self, job_id: int) -> Job | None:
        row = self._db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return _job(row) if row else None


def _job(row: sqlite3.Row) -> Job:
    return Job(
        row["id"], row["account"], row["kind"], row["profile"], row["attempts"], row["queued_at"]
    )
