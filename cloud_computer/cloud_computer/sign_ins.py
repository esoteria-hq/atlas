"""The user's saved sign-ins: one store of cookies and local storage by origin for every task
(docs/adr/2026-10-29-sign-ins-are-saved-once-for-every-task.md,
docs/adr/2026-11-15-commands-never-read-the-saved-sign-ins.md,
docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md).
"""

import asyncio
import json
import logging
import os
import stat
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple, cast

from cloud_computer.async_cleanup import finish_cleanup
from cloud_computer.file_flags import sync_folder

Cookie = dict[str, Any]
Items = dict[str, str]


class CookieAt(NamedTuple):
    """A cookie at a revision of the store: None where it was signed out."""

    cookie: Cookie | None
    revision: int


class ItemsAt(NamedTuple):
    items: Items
    revision: int


# Chrome keeps no cookie past 400 days, so an older sign-out matches nothing a profile holds.
_SIGN_OUT_KEPT_SECONDS = 400 * 86400
_SESSION_KEPT_SECONDS = 7 * 86400
_HELD_RENEWAL_SECONDS = 3600
_TEMPORARY_PREFIX = ".sign-ins-"
STORE_FOLDER = 0o700
STORE_FILE = 0o600

log = logging.getLogger(__name__)


def cookie_key(cookie: Cookie) -> str:
    """One cookie's identity: its name, domain, path and partition, as Chrome tells them apart."""
    return json.dumps(
        [cookie["name"], cookie["domain"], cookie.get("path", "/"), cookie.get("partitionKey")],
        sort_keys=True,
    )


@dataclass(frozen=True)
class Changes:
    """What one browser saw change since it last wrote back. Each change names the revision of
    the stored entry the browser last loaded or wrote (0 where it knew of none)."""

    cookies: dict[str, CookieAt] = field(default_factory=dict[str, CookieAt])
    origins: dict[str, ItemsAt] = field(default_factory=dict[str, ItemsAt])
    held: dict[str, int] = field(default_factory=dict[str, int])

    def __bool__(self) -> bool:
        return bool(self.cookies or self.origins or self.held)


@dataclass(frozen=True)
class Written:
    """For each change a browser wrote back: the revision it was stored at, or, where another
    browser wrote a change this one hadn't seen, that stored entry, which the browser takes."""

    cookie_revisions: dict[str, int] = field(default_factory=dict[str, int])
    origin_revisions: dict[str, int] = field(default_factory=dict[str, int])
    newer_cookies: dict[str, CookieAt] = field(default_factory=dict[str, CookieAt])
    newer_origins: dict[str, ItemsAt] = field(default_factory=dict[str, ItemsAt])


@dataclass(frozen=True)
class Saved:
    """The store as a starting browser loads it, each entry with its revision."""

    cookies: dict[str, CookieAt]
    origins: dict[str, ItemsAt]


class SignIns:
    """The per-user store on the data disk; one instance per service, shared by every browser."""

    def __init__(self, data: Path) -> None:
        self._folder = data / "sign-ins"
        self._folder.mkdir(mode=STORE_FOLDER, parents=True, exist_ok=True)
        keep_mode(self._folder, STORE_FOLDER)
        self._file = self._folder / "sign-ins.json"
        self._carried_over = self._folder / "carried-over"
        _remove_unfinished_writes(self._folder)
        stored = _read_or_set_aside(self._file)
        self._cookies: dict[str, dict[str, Any]] = stored.get("cookies", {})
        self._origins: dict[str, dict[str, Any]] = stored.get("origins", {})
        self._revision = int(stored.get("revision", 0))
        self._writing = asyncio.Lock()
        # Carrying older task profiles' sign-ins in, while it runs; browsers start after it.
        self.carrying_over: asyncio.Task[None] | None = None
        self._landing: set[asyncio.Task[None]] = set()

    def landing(self, write: asyncio.Task[None]) -> None:
        """A browser's write back that may outlast its caller's wait (`landed`)."""
        self._landing.add(write)
        write.add_done_callback(self._landing.discard)

    async def landed(self) -> None:
        """Until every write back going now has ended, so a browser starting reads what the
        others' requests changed. Each write ends by its browser's operation deadline."""
        if self._landing:
            await asyncio.wait(set(self._landing))

    @property
    def carried_over(self) -> bool:
        return self._carried_over.exists()

    def saved(self) -> Saved:
        now = time.time()
        return Saved(
            cookies={
                key: CookieAt(entry.get("cookie"), _revision(entry))
                for key, entry in self._cookies.items()
                if _kept(entry, now)
            },
            origins={
                origin: ItemsAt(dict(entry["items"]), _revision(entry))
                for origin, entry in self._origins.items()
            },
        )

    async def write_back(self, changes: Changes) -> Written:
        """Merge one browser's changes over what is stored and keep the result on disk before
        returning. A change goes in only where the stored entry is still the one the browser
        saw (or none is stored); otherwise the stored entry is answered for the browser to take.
        A write cancelled part-way still finishes before the next one starts."""
        written = Written()
        if not changes:
            return written
        async with self._writing:
            now = time.time()
            changed = False
            for key, change in changes.cookies.items():
                entry = self._cookies.get(key)
                if entry is not None and _revision(entry) != change.revision:
                    written.newer_cookies[key] = CookieAt(entry.get("cookie"), _revision(entry))
                    continue
                self._revision += 1
                stored = (
                    {"cookie": change.cookie, "changed": now}
                    if change.cookie
                    else {"signed_out": now}
                )
                self._cookies[key] = stored | {"revision": self._revision}
                written.cookie_revisions[key] = self._revision
                changed = True
            for origin, change in changes.origins.items():
                entry = self._origins.get(origin)
                if entry is not None and _revision(entry) != change.revision:
                    written.newer_origins[origin] = ItemsAt(dict(entry["items"]), _revision(entry))
                    continue
                self._revision += 1
                self._origins[origin] = {
                    "items": change.items,
                    "changed": now,
                    "revision": self._revision,
                }
                written.origin_revisions[origin] = self._revision
                changed = True
            for key, seen in changes.held.items():
                entry = self._cookies.get(key)
                if entry is None or "cookie" not in entry or _revision(entry) != seen:
                    continue
                changed = changed or now - _held(entry) >= _HELD_RENEWAL_SECONDS
                entry["held"] = now
            kept = {key: entry for key, entry in self._cookies.items() if _kept(entry, now)}
            changed = changed or len(kept) != len(self._cookies)
            self._cookies = kept
            if changed:
                await self._keep()
        return written

    async def carry_over(
        self, cookies: list[tuple[Cookie, float]], origins: dict[str, tuple[Items, float]]
    ) -> None:
        """Merge sign-ins older task profiles held, each with when it last changed (seconds
        since 1970): one goes in only where the store holds nothing written later, a sign-out
        included. Then mark carrying over done. Running it again with the same sign-ins changes
        nothing."""
        async with self._writing:
            changed = False
            for cookie, when in cookies:
                key = cookie_key(cookie)
                if _written(self._cookies.get(key)) < when:
                    self._revision += 1
                    self._cookies[key] = {
                        "cookie": cookie,
                        "changed": when,
                        "revision": self._revision,
                    }
                    changed = True
            for origin, (items, when) in origins.items():
                if _written(self._origins.get(origin)) < when:
                    self._revision += 1
                    self._origins[origin] = {
                        "items": items,
                        "changed": when,
                        "revision": self._revision,
                    }
                    changed = True
            if changed:
                await self._keep()
            await finish_cleanup(asyncio.to_thread(_save, self._carried_over, ""))

    async def _keep(self) -> None:
        snapshot = json.dumps(
            {"revision": self._revision, "cookies": self._cookies, "origins": self._origins}
        )
        await finish_cleanup(asyncio.to_thread(_save, self._file, snapshot))


def _read_or_set_aside(file: Path) -> dict[str, Any]:
    try:
        stored: object = json.loads(file.read_bytes())
        if _readable(stored):
            return cast(dict[str, Any], stored)
    except FileNotFoundError:
        return {}
    except ValueError:
        pass
    aside = file.with_name(f"sign-ins.unreadable-{time.strftime('%Y%m%dT%H%M%S')}.json")
    os.replace(file, aside)
    log.error("The saved sign-ins couldn't be read; set aside as %s, starting empty.", aside.name)
    return {}


def _readable(stored: object) -> bool:
    if not isinstance(stored, dict):
        return False
    shape = cast(dict[str, Any], stored)
    cookies, origins = shape.get("cookies", {}), shape.get("origins", {})
    return (
        isinstance(shape.get("revision", 0), int)
        and isinstance(cookies, dict)
        and isinstance(origins, dict)
        and all(_cookie_entry(entry) for entry in cast(dict[str, object], cookies).values())
        and all(_origin_entry(entry) for entry in cast(dict[str, object], origins).values())
    )


def _cookie_entry(entry: object) -> bool:
    if not isinstance(entry, dict):
        return False
    shape = cast(dict[str, Any], entry)
    if "cookie" in shape:
        return isinstance(shape["cookie"], dict) and isinstance(shape.get("changed"), int | float)
    return isinstance(shape.get("signed_out"), int | float)


def _origin_entry(entry: object) -> bool:
    return isinstance(entry, dict) and isinstance(cast(dict[str, Any], entry).get("items"), dict)


def _revision(entry: dict[str, Any]) -> int:
    return int(entry.get("revision", 0))


def _written(entry: dict[str, Any] | None) -> float:
    if entry is None:
        return float("-inf")
    return float(entry["changed"] if "changed" in entry else entry["signed_out"])


def _held(entry: dict[str, Any]) -> float:
    return float(entry.get("held", entry["changed"]))


def _kept(entry: dict[str, Any], now: float) -> bool:
    if "cookie" not in entry:
        return now - entry["signed_out"] < _SIGN_OUT_KEPT_SECONDS
    if entry["cookie"].get("session", False):
        return now - _held(entry) < _SESSION_KEPT_SECONDS
    expires = entry["cookie"].get("expires", -1)
    return not 0 < expires < now


def keep_mode(path: Path, mode: int) -> None:
    """Give `path` the permissions `mode`, keeping a folder's set-group-ID bit (Linux hands the
    folder's group on to what is made in it)."""
    os.chmod(path, mode | (os.stat(path).st_mode & stat.S_ISGID))


def _save(path: Path, text: str) -> None:
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=_TEMPORARY_PREFIX)
    try:
        with os.fdopen(descriptor, "w") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.chmod(temporary, STORE_FILE)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    sync_folder(path.parent)


def _remove_unfinished_writes(folder: Path) -> None:
    for unfinished in folder.iterdir():
        if unfinished.name.startswith(_TEMPORARY_PREFIX) or unfinished.name == "sign-ins.next":
            unfinished.unlink(missing_ok=True)
