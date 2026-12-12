"""The gateway's own store: Accounts, the Devices signed in to them, each profile's token,
(`atlas.gateway.plans`) each Account's Plan, (`atlas.gateway.invites`) its invite link, its
guests and the days each earned it, and (`atlas.gateway.feedback`) what its user told Esoteria.

SQLite at `paths.GATEWAY_ACCOUNTS`, which only the gateway and root (profilectl and the builder)
reach; no profile can read it (docs/adr/2026-10-17-accounts-and-a-key-per-device.md). An Account is
made at its first sign-in, before it has a profile: one is built for it once its Plan starts
(docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md). Its Devices belong
to it, so someone with no Plan yet is still signed in. The profile's token is kept whole, as the
gateway presents it on a Device's behalf; a Device's key only as its SHA-256. A website Device ends
after `WEBSITE_IDLE` unused and `WEBSITE_LIFETIME` at most; a desktop Device only when signed out.
An Account is held by the sign-in that first used its email (`record_sign_in`), then its subject.
"""

import re
import secrets
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from atlas.bearer import token_digest
from atlas.gateway.feedback import Feedback
from atlas.gateway.invites import Invites
from atlas.gateway.jobs import Jobs
from atlas.gateway.plans import Plans

# "desktop" is the bearer credential class on /account, also used by native phones.
type DeviceKind = Literal["website", "desktop"]
type NativePlatform = Literal["ios"]

DAY = 86_400.0
WEBSITE_IDLE = 30 * DAY
WEBSITE_LIFETIME = 90 * DAY
# A Device's last seen moves at most this often, so a busy socket doesn't write on every request.
SEEN_EVERY = 60.0
# How long a sign-in started at a provider may take to come back.
SIGN_IN_FOR = 600.0
# How long the desktop app has to trade the code its browser brought back.
DESKTOP_CODE_FOR = 300.0

# Each schema change appended, never edited; the store's `user_version` is how many have run.
_MIGRATIONS = (
    """
CREATE TABLE profiles (
    name TEXT PRIMARY KEY,
    token TEXT NOT NULL
);
CREATE TABLE accounts (
    id TEXT PRIMARY KEY,
    -- Null for one made by hand for a profile before its email was known (profilectl create).
    email TEXT UNIQUE,
    name TEXT,
    issuer TEXT,
    subject TEXT,
    created_at REAL NOT NULL,
    signed_in_at REAL,
    profile TEXT UNIQUE REFERENCES profiles(name) ON DELETE SET NULL,
    -- Its Plan ended: its profile is stopped, and deleted after keep_until.
    locked_at REAL,
    keep_until REAL,
    UNIQUE (issuer, subject)
);
CREATE TABLE devices (
    id TEXT PRIMARY KEY,
    account TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('website', 'desktop')),
    label TEXT NOT NULL,
    key_sha256 TEXT NOT NULL UNIQUE,
    created_at REAL NOT NULL,
    last_seen_at REAL NOT NULL,
    signed_out_at REAL
);
CREATE TABLE desktop_codes (
    code_sha256 TEXT PRIMARY KEY,
    account TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    challenge TEXT NOT NULL,
    return_to TEXT NOT NULL,
    label TEXT NOT NULL,
    made_at REAL NOT NULL
);
CREATE TABLE sign_ins (
    state TEXT PRIMARY KEY,
    browser_sha256 TEXT NOT NULL,
    provider TEXT NOT NULL,
    nonce TEXT NOT NULL,
    verifier TEXT NOT NULL,
    next TEXT NOT NULL,
    started_at REAL NOT NULL
);
CREATE TABLE plans (
    account TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('paid', 'free')),
    -- Paid: Stripe's subscription status, or 'refunded'. Free: 'active' or 'ended'.
    status TEXT NOT NULL,
    -- Paid: the end of the period paid for. Free: its end, null for none.
    until REAL,
    payment_failed_at REAL,
    -- Paid: whether Stripe charges it again at `until` (0 once it's cancelled).
    renews INTEGER NOT NULL DEFAULT 1,
    customer TEXT,
    subscription TEXT UNIQUE,
    started_at REAL NOT NULL
);
CREATE TABLE free_plans (
    email TEXT PRIMARY KEY,
    until REAL,
    added_at REAL NOT NULL,
    given_at REAL
);
CREATE TABLE jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    -- `forget`: the Account deleted itself; its profile and data go, then the Account.
    kind TEXT NOT NULL CHECK (kind IN ('build', 'lock', 'unlock', 'delete', 'forget')),
    -- A build's profile name, chosen before anything is made, so a retry makes the same one.
    profile TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    not_before REAL NOT NULL,
    queued_at REAL NOT NULL,
    finished_at REAL,
    failed_at REAL,
    error TEXT
);
CREATE TABLE waiting (
    account TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
    since REAL NOT NULL,
    told_at REAL
);
CREATE TABLE stripe_events (
    id TEXT PRIMARY KEY,
    handled_at REAL NOT NULL
);
CREATE TABLE notices (
    -- What the builder has told Slack or emailed once, so a sweep doesn't tell it twice.
    key TEXT PRIMARY KEY,
    told_at REAL NOT NULL
);
""",
    """
CREATE TABLE invites (
    code TEXT PRIMARY KEY,
    account TEXT NOT NULL UNIQUE REFERENCES accounts(id) ON DELETE CASCADE,
    places INTEGER NOT NULL,
    made_at REAL NOT NULL
);
CREATE TABLE guests (
    account TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
    -- The invite's code, kept as text: a guest outlives the Account that invited them.
    invite TEXT NOT NULL,
    inviter TEXT REFERENCES accounts(id) ON DELETE SET NULL,
    joined_at REAL NOT NULL,
    -- When their free week started; null until it does.
    started_at REAL
);
CREATE INDEX guests_by_invite ON guests (invite);
""",
    """
-- Everyone who joined through an invite link or had a Plan, by normalised email, kept when their
-- Account is deleted: only an email not here is someone new, who may take a free week.
CREATE TABLE not_new (
    email TEXT PRIMARY KEY,
    -- The invite it joined through, whose place it keeps for good; null when it only had a Plan.
    invite TEXT,
    at REAL NOT NULL
);
CREATE INDEX not_new_by_invite ON not_new (invite);
INSERT OR IGNORE INTO not_new (email, invite, at)
    SELECT accounts.email, guests.invite, guests.joined_at
    FROM guests JOIN accounts ON accounts.id = guests.account
    WHERE accounts.email IS NOT NULL;
INSERT OR IGNORE INTO not_new (email, invite, at)
    SELECT accounts.email, NULL, plans.started_at
    FROM plans JOIN accounts ON accounts.id = plans.account
    WHERE accounts.email IS NOT NULL;
""",
    """
-- An Account's ask to be emailed its invite's phone page, until the builder sends it; `tries`
-- counts the sweeps that couldn't.
CREATE TABLE invite_emails (
    account TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
    asked_at REAL NOT NULL,
    tries INTEGER NOT NULL DEFAULT 0
);
""",
    """
-- The inviter's reward for the guest: null until the builder settles it, once.
ALTER TABLE guests ADD COLUMN rewarded_at REAL;
ALTER TABLE guests ADD COLUMN reward TEXT CHECK (reward IN ('free-days', 'paid-days', 'nothing'));
-- The inviter's new end or next charge; a paid one is aimed here before Stripe is asked.
ALTER TABLE guests ADD COLUMN reward_until REAL;
-- How often Stripe refused to push the paid inviter's charge back; settled as nothing at a few.
ALTER TABLE guests ADD COLUMN reward_refusals INTEGER NOT NULL DEFAULT 0;
""",
    """
CREATE TABLE feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    -- Null once the Account is gone; the email it came from is kept.
    account TEXT REFERENCES accounts(id) ON DELETE SET NULL,
    email TEXT,
    -- Unique within its Account: the profile's own key for it, or `week-ended`, kept once.
    key TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('tell-us', 'day-2', 'day-6', 'week-ended')),
    words TEXT NOT NULL,
    said_at REAL NOT NULL,
    -- When the Accounts Slack channel heard it; null until then.
    told_at REAL,
    UNIQUE (account, key)
);
""",
    """
-- Whose model key the Plan's Atlas runs on: Esoteria's (the full Plan, a Free plan) or the
-- user's own (the Own-key plan).
ALTER TABLE plans ADD COLUMN runs_on TEXT NOT NULL DEFAULT 'atlas-key'
    CHECK (runs_on IN ('atlas-key', 'own-key'));
""",
    """
ALTER TABLE devices ADD COLUMN platform TEXT
    CHECK (platform IS NULL OR (kind = 'desktop' AND platform = 'ios'));
""",
)


@dataclass(frozen=True)
class Device:
    id: str
    account: str
    kind: DeviceKind
    label: str
    created_at: float
    last_seen_at: float
    platform: NativePlatform | None = None


@dataclass(frozen=True)
class AccountIdentity:
    """The provider sign-in details held on an Account; each is None until its first sign-in."""

    email: str | None = None
    name: str | None = None
    issuer: str | None = None
    signed_in_at: float | None = None


@dataclass(frozen=True)
class AccountLock:
    """When a Locked Account was locked and how long its data stays before deletion."""

    locked_at: float
    keep_until: float | None = None


@dataclass(frozen=True)
class Account:
    """`issuer` is the provider whose sign-in holds it, None until its first; `profile` None until
    one is built for it; `keep_until` set once Locked."""

    id: str
    profile: str | None
    identity: AccountIdentity
    lock: AccountLock | None = None

    @property
    def email(self) -> str | None:
        return self.identity.email

    @property
    def name(self) -> str | None:
        return self.identity.name

    @property
    def issuer(self) -> str | None:
        return self.identity.issuer

    @property
    def signed_in_at(self) -> float | None:
        return self.identity.signed_in_at

    @property
    def locked_at(self) -> float | None:
        return self.lock.locked_at if self.lock is not None else None

    @property
    def keep_until(self) -> float | None:
        return self.lock.keep_until if self.lock is not None else None


class EmailTaken(Exception):
    """The email is another Account's."""


@dataclass(frozen=True)
class DesktopCode:
    """A desktop's sign-in the user said yes to, waiting for the app to trade it."""

    account: str
    challenge: str
    return_to: str
    label: str


@dataclass(frozen=True)
class SignIn:
    """A sign-in sent to a provider: what its return must match, and where it goes after."""

    provider: str
    nonce: str
    verifier: str
    next: str


def normal_email(email: str) -> str:
    return email.strip().lower()


def profile_name_for(email: str, taken: Callable[[str], bool]) -> str:
    """A profile name from the email's local part: lowercase letters and digits, starting with a
    letter, 22 characters at most, then `2`, `3`… past the names `taken` says exist. No dashes:
    systemd reads a dash in `atlas-<name>.slice` as a parent slice, so `priya-shah` and
    `priya-lee` would share one `atlas-priya.slice` and its one user's memory."""
    local = normal_email(email).partition("@")[0]
    base = re.sub(r"[^a-z0-9]+", "", local)[:22]
    if not base:
        base = "user"
    elif not base[0].isalpha():
        base = f"user{base}"[:22]
    name, n = base, 1
    while taken(name):
        n += 1
        name = f"{base}{n}"
    return name


class Accounts:
    """One connection, used from one thread at a time (the gateway's loop, profilectl, or the
    builder). `plans` is each Account's Plan, `jobs` the builder's, `invites` each Account's
    invite link and its guests and `feedback` what users told Esoteria, on the same connection."""

    def __init__(self, path: Path, *, now: Callable[[], float] = time.time) -> None:
        self._now = now
        self._db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        # Waiting first: the gateway and the builder may open it at once.
        self._db.execute("PRAGMA busy_timeout=5000")
        _write_ahead(self._db)
        self._db.execute("PRAGMA foreign_keys=ON")
        _migrate(self._db)
        self.plans = Plans(self._db, now)
        self.jobs = Jobs(self._db, now)
        self.invites = Invites(self._db, now, self.plans, self.jobs)
        self.feedback = Feedback(self._db, now)

    def close(self) -> None:
        self._db.close()

    def set_profile_token(self, profile: str, token: str) -> None:
        self._db.execute(
            "INSERT INTO profiles (name, token) VALUES (?, ?)"
            " ON CONFLICT (name) DO UPDATE SET token = excluded.token",
            (profile, token),
        )

    def profile_token(self, profile: str) -> str | None:
        row = self._db.execute("SELECT token FROM profiles WHERE name = ?", (profile,)).fetchone()
        return row["token"] if row else None

    def forget_profile(self, profile: str) -> None:
        """The profile's token; its Account, if any, keeps its email and Plan but no profile, and
        its Devices are signed out."""
        account = self.account_of_profile(profile)
        if account is not None:
            self.sign_out_every(account.id)
        self._db.execute("DELETE FROM profiles WHERE name = ?", (profile,))

    def make_account(self, email: str | None, *, profile: str | None = None) -> Account:
        """A new Account for `email` (None: one made by hand for `profile`); `EmailTaken` when
        another Account has the email."""
        if email is not None and self.account_for_email(email) is not None:
            raise EmailTaken(email)
        account_id = f"acc_{secrets.token_hex(8)}"
        self._db.execute(
            "INSERT INTO accounts (id, email, created_at, profile) VALUES (?, ?, ?, ?)",
            (account_id, normal_email(email) if email else None, self._now(), profile),
        )
        made = self.account(account_id)
        assert made is not None
        return made

    def set_email(self, account_id: str, email: str) -> Account:
        """`email` the Account's, in place of any it had, a new one held by no sign-in yet;
        `EmailTaken` when another Account has it."""
        email = normal_email(email)
        taken = self.account_for_email(email)
        if taken is not None and taken.id != account_id:
            raise EmailTaken(email)
        self._db.execute(
            "UPDATE accounts SET email = ?,"
            " issuer = CASE WHEN email = ? THEN issuer END,"
            " subject = CASE WHEN email = ? THEN subject END WHERE id = ?",
            (email, email, email, account_id),
        )
        account = self.account(account_id)
        assert account is not None
        return account

    def give_profile(self, account_id: str, profile: str) -> None:
        """The built `profile` is the Account's, and it is no longer Locked."""
        self._db.execute(
            "UPDATE accounts SET profile = ?, locked_at = NULL, keep_until = NULL WHERE id = ?",
            (profile, account_id),
        )

    def forget(self, account_id: str) -> None:
        """The Account gone, with its Devices, Plan, jobs and place on the waiting list; its email
        off the Free plan guest list, and kept as not new when it had a Plan or joined through an
        invite (`atlas.gateway.invites`). Its profile must be deleted first."""
        account = self.account(account_id)
        if account is not None and account.email:
            self._db.execute("DELETE FROM free_plans WHERE email = ?", (account.email,))
            self.invites.keep_as_not_new(account.id, account.email)
        self._db.execute("DELETE FROM accounts WHERE id = ?", (account_id,))

    def lock(self, account_id: str, keep_until: float) -> None:
        self._db.execute(
            "UPDATE accounts SET locked_at = ?, keep_until = ? WHERE id = ?",
            (self._now(), keep_until, account_id),
        )

    def unlock(self, account_id: str) -> None:
        self._db.execute(
            "UPDATE accounts SET locked_at = NULL, keep_until = NULL WHERE id = ?", (account_id,)
        )

    def account(self, account_id: str) -> Account | None:
        row = self._db.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
        return _account(row) if row else None

    def account_of_profile(self, profile: str) -> Account | None:
        row = self._db.execute("SELECT * FROM accounts WHERE profile = ?", (profile,)).fetchone()
        return _account(row) if row else None

    def account_for_email(self, email: str) -> Account | None:
        row = self._db.execute(
            "SELECT * FROM accounts WHERE email = ?", (normal_email(email),)
        ).fetchone()
        return _account(row) if row else None

    def account_for_subject(self, issuer: str, subject: str) -> Account | None:
        row = self._db.execute(
            "SELECT * FROM accounts WHERE issuer = ? AND subject = ?", (issuer, subject)
        ).fetchone()
        return _account(row) if row else None

    def every_account(self) -> list[Account]:
        """Every Account, the oldest first."""
        rows = self._db.execute("SELECT * FROM accounts ORDER BY created_at, id").fetchall()
        return [_account(row) for row in rows]

    def record_sign_in(self, account_id: str, issuer: str, subject: str, name: str | None) -> None:
        """The Account is held by this sign-in's subject from now on."""
        self._db.execute(
            "UPDATE accounts SET issuer = ?, subject = ?, name = coalesce(?, name),"
            " signed_in_at = ? WHERE id = ?",
            (issuer, subject, name, self._now(), account_id),
        )

    def start_sign_in(self, browser: str, sign_in: SignIn) -> str:
        """A state for the provider to bring back, good once, for `browser`'s secret alone."""
        now = self._now()
        state = secrets.token_urlsafe(32)
        self._db.execute("DELETE FROM sign_ins WHERE started_at < ?", (now - SIGN_IN_FOR,))
        self._db.execute(
            "INSERT INTO sign_ins (state, browser_sha256, provider, nonce, verifier, next,"
            " started_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                state,
                token_digest(browser),
                sign_in.provider,
                sign_in.nonce,
                sign_in.verifier,
                sign_in.next,
                now,
            ),
        )
        return state

    def finish_sign_in(self, state: str, browser: str | None) -> SignIn | None:
        """The sign-in `state` names, used up; None for one unknown, used, too old, or brought
        back by a browser other than the one that started it."""
        row = self._db.execute(
            "DELETE FROM sign_ins WHERE state = ? RETURNING *", (state,)
        ).fetchone()
        if (
            row is None
            or browser is None
            or not secrets.compare_digest(row["browser_sha256"], token_digest(browser))
            or self._now() - row["started_at"] > SIGN_IN_FOR
        ):
            return None
        return SignIn(row["provider"], row["nonce"], row["verifier"], row["next"])

    def make_desktop_code(self, code: DesktopCode) -> str:
        """A one-time code for the app at `return_to`, good for `DESKTOP_CODE_FOR`."""
        now = self._now()
        made = secrets.token_urlsafe(32)
        self._db.execute("DELETE FROM desktop_codes WHERE made_at < ?", (now - DESKTOP_CODE_FOR,))
        self._db.execute(
            "INSERT INTO desktop_codes (code_sha256, account, challenge, return_to, label,"
            " made_at) VALUES (?, ?, ?, ?, ?, ?)",
            (token_digest(made), code.account, code.challenge, code.return_to, code.label, now),
        )
        return made

    def take_desktop_code(self, code: str) -> DesktopCode | None:
        """The sign-in `code` names, used up whatever the trade's outcome; None for one unknown,
        used or too old."""
        row = self._db.execute(
            "DELETE FROM desktop_codes WHERE code_sha256 = ? RETURNING *", (token_digest(code),)
        ).fetchone()
        if row is None or self._now() - row["made_at"] > DESKTOP_CODE_FOR:
            return None
        return DesktopCode(row["account"], row["challenge"], row["return_to"], row["label"])

    def add_device(
        self,
        account_id: str,
        kind: DeviceKind,
        label: str,
        *,
        platform: NativePlatform | None = None,
    ) -> tuple[Device, str]:
        """A new Device of the Account and its key, shown only here."""
        key = secrets.token_hex(32)
        now = self._now()
        device = Device(f"dev_{secrets.token_hex(8)}", account_id, kind, label, now, now, platform)
        self._db.execute(
            "INSERT INTO devices (id, account, kind, label, key_sha256, created_at, last_seen_at,"
            " platform) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (device.id, account_id, kind, label, token_digest(key), now, now, platform),
        )
        return device, key

    def first_desktop_at(self, account_id: str) -> float | None:
        """When the Account first signed in to the desktop app, signed out since or not."""
        row = self._db.execute(
            "SELECT min(created_at) FROM devices WHERE account = ? AND kind = 'desktop'",
            (account_id,),
        ).fetchone()
        return row[0]

    def device_for(self, key: str) -> Device | None:
        """The live Device `key` belongs to, its last seen moved to now; None for a key no Device
        has, or one signed out or expired."""
        row = self._db.execute(
            "SELECT * FROM devices WHERE key_sha256 = ? AND signed_out_at IS NULL",
            (token_digest(key),),
        ).fetchone()
        if row is None:
            return None
        device = _device(row)
        now = self._now()
        if _expired(device, now):
            return None
        if now - device.last_seen_at >= SEEN_EVERY:
            self._db.execute("UPDATE devices SET last_seen_at = ? WHERE id = ?", (now, device.id))
        return device

    def devices(self, account_id: str) -> list[Device]:
        """The Account's live Devices, the last seen first."""
        now = self._now()
        rows = self._db.execute(
            "SELECT * FROM devices WHERE account = ? AND signed_out_at IS NULL"
            " ORDER BY last_seen_at DESC",
            (account_id,),
        ).fetchall()
        return [device for device in map(_device, rows) if not _expired(device, now)]

    def sign_out(self, account_id: str, device_id: str) -> bool:
        """Whether a live Device of the Account was signed out."""
        cursor = self._db.execute(
            "UPDATE devices SET signed_out_at = ?"
            " WHERE id = ? AND account = ? AND signed_out_at IS NULL",
            (self._now(), device_id, account_id),
        )
        return cursor.rowcount > 0

    def sign_out_every(self, account_id: str) -> int:
        """Every live Device of the Account signed out; how many were."""
        return self.sign_out_others(account_id, keep="")

    def sign_out_others(self, account_id: str, keep: str) -> int:
        """Every live Device of the Account but `keep` signed out; how many were."""
        cursor = self._db.execute(
            "UPDATE devices SET signed_out_at = ?"
            " WHERE account = ? AND id != ? AND signed_out_at IS NULL",
            (self._now(), account_id, keep),
        )
        return cursor.rowcount


def _write_ahead(db: sqlite3.Connection) -> None:
    """The store in WAL mode, which it keeps once set. Setting it doesn't wait on another opener's
    lock as other statements do, so a new store opened twice at once tries again for a while."""
    deadline = time.monotonic() + 5  # real clock: a time limit on another opener's lock
    while True:
        try:
            db.execute("PRAGMA journal_mode=WAL")
        except sqlite3.OperationalError:
            if time.monotonic() > deadline:  # real clock: a time limit on another opener's lock
                raise
            time.sleep(0.01)
        else:
            return


def _migrate(db: sqlite3.Connection) -> None:
    """Run the migrations this store hasn't, under its write lock: the gateway and the builder
    may open it at once, and the one that waits finds them run."""
    if db.execute("PRAGMA user_version").fetchone()[0] == len(_MIGRATIONS):
        return
    db.execute("BEGIN IMMEDIATE")
    try:
        ran = db.execute("PRAGMA user_version").fetchone()[0]
        for script in _MIGRATIONS[ran:]:
            for statement in _statements(script):
                db.execute(statement)
        db.execute(f"PRAGMA user_version = {len(_MIGRATIONS)}")
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise


def _statements(script: str) -> list[str]:
    """`script`'s statements one by one (`executescript` would commit the open transaction)."""
    found: list[str] = []
    pending = ""
    for line in script.splitlines(keepends=True):
        if line.lstrip().startswith("--"):
            continue
        pending += line
        if sqlite3.complete_statement(pending):
            found.append(pending.strip())
            pending = ""
    return found


def _account(row: sqlite3.Row) -> Account:
    lock = (
        AccountLock(row["locked_at"], row["keep_until"])
        if row["locked_at"] is not None or row["keep_until"] is not None
        else None
    )
    return Account(
        row["id"],
        row["profile"],
        AccountIdentity(row["email"], row["name"], row["issuer"], row["signed_in_at"]),
        lock,
    )


def _device(row: sqlite3.Row) -> Device:
    return Device(
        row["id"],
        row["account"],
        row["kind"],
        row["label"],
        row["created_at"],
        row["last_seen_at"],
        row["platform"],
    )


def _expired(device: Device, now: float) -> bool:
    return device.kind == "website" and (
        now - device.last_seen_at > WEBSITE_IDLE or now - device.created_at > WEBSITE_LIFETIME
    )
