"""One task browser's part in the saved sign-ins: load the store at start, write changes back.

browser-use's storage reader drops empty origins and answers nothing on a failed read: not used.
"""

import asyncio
import contextlib
import json
import logging
from typing import Any, cast
from urllib.parse import urlsplit

from browser_use.browser.events import TabCreatedEvent
from browser_use.browser.watchdogs.storage_state_watchdog import (
    StorageStateWatchdog,
)

from cloud_computer.browser_startup import ReadySession
from cloud_computer.sign_ins import (
    Changes,
    Cookie,
    CookieAt,
    Items,
    ItemsAt,
    Saved,
    SignIns,
    Written,
    cookie_key,
)

_PUT = """(function () {{
  if (window.location && window.location.origin !== {origin}) return;
  try {{
    window.localStorage.clear();
    for (const [name, value] of {items}) window.localStorage.setItem(name, value);
  }} catch (e) {{}}
}})();"""

_LOG = logging.getLogger(__name__)
_SAVE_SECONDS = 2.0
_CARRY_OVER_WAIT_SECONDS = 120.0


class BrowserSignIns:
    """What this browser last loaded, wrote or took, so only its own changes are written."""

    def __init__(self, store: SignIns) -> None:
        self._store = store
        self._cookies: dict[str, str] = {}
        self._origins: dict[str, Items] = {}
        self._changed_origins: dict[str, Items] = {}
        self._cookie_revisions: dict[str, int] = {}
        self._origin_revisions: dict[str, int] = {}
        # Chrome tells one page's events to every session attached to it.
        self._pending: dict[str, Items] = {}
        self._scripts: dict[str, list[tuple[str, str, str]]] = {}
        self._tabs: set[str] = set()
        self._settling: set[str] = set()
        self._following: set[asyncio.Task[None]] = set()
        self._session: ReadySession | None = None
        self._writing = asyncio.Lock()
        self._running: asyncio.Task[None] | None = None
        self._queued: asyncio.Task[None] | None = None
        self._closing = False

    async def before_start(self) -> None:
        """Wait, two minutes at most, while older profiles' sign-ins are carried into the store."""
        if (carrying := self._store.carrying_over) is not None:
            await asyncio.wait({carrying}, timeout=_CARRY_OVER_WAIT_SECONDS)

    async def load(self, session: ReadySession) -> None:
        """Put the store's sign-ins into this browser before any page of a site loads.

        A part Chrome refuses is left out rather than keeping the browser from starting."""
        self._session = session
        saved = self._store.saved()
        self._cookie_revisions = {key: stored.revision for key, stored in saved.cookies.items()}
        self._origin_revisions = {
            origin: stored.revision for origin, stored in saved.origins.items()
        }
        with contextlib.suppress(Exception):
            await _load_cookies(session, saved)
        self._cookies = {cookie_key(cookie): _version(cookie) for cookie in await _cookies(session)}
        self._origins = {origin: stored.items for origin, stored in saved.origins.items()}
        self._pending, self._scripts = dict(self._origins), {}
        self._tabs, self._settling = set(), set()
        self._changed_origins = {}
        self._closing = False
        session.cdp_client.register.Page.frameNavigated(self._navigated)
        # Chrome's storage events keep what a page changed before leaving its origin (a sign-out).
        for changed in (
            session.cdp_client.register.DOMStorage.domStorageItemAdded,
            session.cdp_client.register.DOMStorage.domStorageItemUpdated,
            session.cdp_client.register.DOMStorage.domStorageItemRemoved,
            session.cdp_client.register.DOMStorage.domStorageItemsCleared,
        ):
            changed(self._storage_changed)
        session.event_bus.on(TabCreatedEvent, self._tab_created)
        with contextlib.suppress(Exception):
            first = await session.get_or_create_cdp_session()
            await self._add_scripts(first.target_id, first.session_id)

    async def _tab_created(self, event: TabCreatedEvent) -> None:
        session = self._session
        if session is not None:
            with contextlib.suppress(Exception):
                tab = await session.get_or_create_cdp_session(event.target_id, focus=False)
                await self._add_scripts(event.target_id, tab.session_id)

    async def save(self, session: ReadySession, *, closing: bool, longest: float) -> None:
        """Write back, never failing the caller: what a write missed stays changed, so the next
        write carries it. Closing, the write is waited for and no write begins after it."""
        if closing:
            self._closing = True
            for going in (self._running, self._queued):
                if going is not None:
                    going.cancel()
            self._queued = None
            await self._begin(session, longest, closing=True)
            return
        if self._closing:
            return
        if self._queued is None or self._queued.done():
            self._queued = self._begin(session, longest, closing=False)
        await asyncio.wait({self._queued}, timeout=_SAVE_SECONDS)

    def _begin(self, session: ReadySession, longest: float, *, closing: bool) -> asyncio.Task[None]:
        write = asyncio.get_running_loop().create_task(self._write(session, longest, closing))
        self._store.landing(write)
        return write

    async def _write(self, session: ReadySession, longest: float, closing: bool) -> None:
        try:
            async with asyncio.timeout(longest), self._writing:
                me = asyncio.current_task()
                if self._queued is me:
                    self._queued = None
                self._running = me
                try:
                    await self._write_back(session)
                finally:
                    self._running = None
        except Exception:  # noqa: BLE001 - a missed write is carried by the next
            if closing:
                _LOG.warning("A closing browser's sign-in changes weren't saved.", exc_info=True)
            else:
                _LOG.debug("A browser's sign-in changes weren't saved yet.", exc_info=True)

    async def _write_back(self, session: ReadySession) -> None:
        jar = {cookie_key(cookie): cookie for cookie in await _cookies(session)}
        written = await self._store.write_back(self._cookie_changes(jar))
        await self._take_cookies(session, jar, written)
        found = await _local_storage(session)
        changed = dict(self._changed_origins)
        found.update(changed)
        origins = {
            origin: ItemsAt(items, self._origin_revisions.get(origin, 0))
            for origin, items in found.items()
            if origin not in self._pending
            and origin not in self._settling
            and items != self._origins.get(origin, {})
        }
        written = await self._store.write_back(Changes(origins=origins))
        await self._take_origins(session, origins, written)
        for origin, items in changed.items():
            if origin in origins and self._changed_origins.get(origin) == items:
                self._changed_origins.pop(origin, None)

    def _storage_changed(self, event: Any, _: str | None) -> None:
        storage = event.get("storageId", {})
        origin = str(storage.get("securityOrigin", ""))
        if (
            not storage.get("isLocalStorage")
            or urlsplit(origin).scheme not in {"http", "https"}
            or origin in self._pending
            or origin in self._settling
        ):
            return
        items = dict(self._changed_origins.get(origin, self._origins.get(origin, {})))
        key = event.get("key")
        if key is None:
            items.clear()
        elif "newValue" in event:
            items[key] = event["newValue"]
        else:
            items.pop(key, None)
        self._changed_origins[origin] = items

    def _cookie_changes(self, jar: dict[str, Cookie]) -> Changes:
        changed = {
            key: CookieAt(cookie, self._cookie_revisions.get(key, 0))
            for key, cookie in jar.items()
            if self._cookies.get(key) != _version(cookie)
        }
        for key in self._cookies.keys() - jar.keys():
            changed[key] = CookieAt(None, self._cookie_revisions.get(key, 0))
        held = {
            key: self._cookie_revisions[key]
            for key, cookie in jar.items()
            if cookie.get("session") and key not in changed and key in self._cookie_revisions
        }
        return Changes(cookies=changed, held=held)

    async def _take_cookies(
        self, session: ReadySession, jar: dict[str, Cookie], written: Written
    ) -> None:
        for key, revision in written.cookie_revisions.items():
            self._cookie_revisions[key] = revision
            _set_version(self._cookies, key, jar.get(key))
        if not written.newer_cookies:
            return
        with contextlib.suppress(Exception):
            await _put_cookies(session, written.newer_cookies, jar)
        now = {cookie_key(cookie): cookie for cookie in await _cookies(session)}
        for key, newer in written.newer_cookies.items():
            self._cookie_revisions[key] = newer.revision
            _set_version(self._cookies, key, now.get(key))

    async def _take_origins(
        self, session: ReadySession, sent: dict[str, ItemsAt], written: Written
    ) -> None:
        for origin, revision in written.origin_revisions.items():
            self._origin_revisions[origin] = revision
            self._origins[origin] = sent[origin].items
        for origin, newer in written.newer_origins.items():
            self._origin_revisions[origin] = newer.revision
            self._origins[origin] = sent[origin].items
            with contextlib.suppress(Exception):
                page = await session.get_or_create_cdp_session()
                await _put_local_storage(session, page.session_id, origin, newer.items)
                self._origins[origin] = newer.items

    def _navigated(self, event: Any, through: str | None) -> None:
        frame = event.get("frame", {})
        tab = self._target_of(through, frame)
        if through is None or tab is None:
            return
        origin = frame.get("securityOrigin")
        settled: str | None = None
        unscripted: Items | None = None
        if origin in self._pending:
            settled, items = origin, self._pending.pop(origin)
            if all(target != tab for target, _, _ in self._scripts.get(origin, [])):
                unscripted = items
                self._settling.add(origin)
        # Called from the CDP client's reader: an awaited send here would wait on itself.
        task = asyncio.get_running_loop().create_task(
            self._follow(tab, through, settled, unscripted)
        )
        self._following.add(task)
        task.add_done_callback(self._following.discard)

    def _target_of(self, through: str | None, frame: dict[str, Any]) -> str | None:
        manager = self._session.session_manager if self._session else None
        if (
            through is not None
            and manager is not None
            and (target := manager.get_target_id_from_session_id(through))
        ):
            return target
        # A tab's main frame has the tab's own id.
        return None if "parentId" in frame else frame.get("id")

    async def _follow(
        self, tab: str, through: str, settled: str | None, unscripted: Items | None
    ) -> None:
        session = self._session
        if session is None:
            return
        if settled is not None:
            seeded = unscripted is None
            if unscripted is not None:
                async with self._writing:
                    try:
                        with contextlib.suppress(Exception):
                            await _put_local_storage(session, through, settled, unscripted)
                            seeded = True
                    finally:
                        if not seeded:
                            self._pending[settled] = unscripted
                        self._settling.discard(settled)
            if seeded:
                for _, added_through, identifier in self._scripts.pop(settled, []):
                    await _remove_script(session, added_through, identifier)
        with contextlib.suppress(Exception):
            await self._add_scripts(tab, through)

    async def _add_scripts(self, tab: str, through: str) -> None:
        session = self._session
        if session is None or tab in self._tabs:
            return
        await session.cdp_client.send.DOMStorage.enable(session_id=through)
        self._tabs.add(tab)
        for origin, items in list(self._pending.items()):
            source = _PUT.format(origin=json.dumps(origin), items=json.dumps(list(items.items())))
            added = await session.cdp_client.send.Page.addScriptToEvaluateOnNewDocument(
                params={"source": source, "runImmediately": True}, session_id=through
            )
            if origin in self._pending:
                self._scripts.setdefault(origin, []).append((tab, through, added["identifier"]))
            else:
                await _remove_script(session, through, added["identifier"])


def _version(cookie: Cookie) -> str:
    return json.dumps(
        [
            cookie.get("value"),
            cookie.get("expires", -1),
            cookie.get("httpOnly"),
            cookie.get("secure"),
            cookie.get("sameSite"),
        ]
    )


def _set_version(versions: dict[str, str], key: str, cookie: Cookie | None) -> None:
    if cookie is None:
        versions.pop(key, None)
    else:
        versions[key] = _version(cookie)


async def _cookies(session: ReadySession) -> list[Cookie]:
    return [dict(cookie) for cookie in await session._cdp_get_cookies()]  # pyright: ignore[reportPrivateUsage] - browser_use reads every cookie only through this private call


async def _load_cookies(session: ReadySession, saved: Saved) -> None:
    present = {cookie_key(cookie): cookie for cookie in await _cookies(session)}
    for key, stored in saved.cookies.items():
        if stored.cookie is None and key in present:
            await _delete_cookie(session, present[key])
    await _put(session, [each.cookie for each in saved.cookies.values() if each.cookie is not None])


async def _put_cookies(
    session: ReadySession, stored: dict[str, CookieAt], jar: dict[str, Cookie]
) -> None:
    for key, each in stored.items():
        if each.cookie is None and key in jar:
            await _delete_cookie(session, jar[key])
    await _put(session, [each.cookie for each in stored.values() if each.cookie is not None])


async def _put(session: ReadySession, cookies: list[Cookie]) -> None:
    if not cookies:
        return
    loader = StorageStateWatchdog(event_bus=session.event_bus, browser_session=session)
    load = loader._load_storage_state  # pyright: ignore[reportPrivateUsage] - browser_use loads cookies only through this private call
    await load({"cookies": cookies})
    landed = {cookie_key(cookie) for cookie in await _cookies(session)}
    for cookie in cookies:
        if cookie_key(cookie) not in landed:
            # Chrome refuses a whole batch for one cookie it won't take; the rest still load.
            await load({"cookies": [cookie]})


async def _delete_cookie(session: ReadySession, cookie: Cookie) -> None:
    page = await session.get_or_create_cdp_session()
    await session.cdp_client.send.Network.deleteCookies(
        params=cast(
            Any,
            {
                "name": cookie["name"],
                "domain": cookie["domain"],
                "path": cookie.get("path", "/"),
                **({"partitionKey": cookie["partitionKey"]} if "partitionKey" in cookie else {}),
            },
        ),
        session_id=page.session_id,
    )


async def _remove_script(session: ReadySession, tab: str, identifier: str) -> None:
    with contextlib.suppress(Exception):
        await session.cdp_client.send.Page.removeScriptToEvaluateOnNewDocument(
            params={"identifier": identifier}, session_id=tab
        )


async def _put_local_storage(session: ReadySession, tab: str, origin: str, items: Items) -> None:
    send = session.cdp_client.send
    storage: Any = {"securityOrigin": origin, "isLocalStorage": True}
    await send.DOMStorage.enable(session_id=tab)
    await send.DOMStorage.clear(params={"storageId": storage}, session_id=tab)
    for name, value in items.items():
        await send.DOMStorage.setDOMStorageItem(
            params={"storageId": storage, "key": name, "value": value}, session_id=tab
        )


async def _local_storage(session: ReadySession) -> dict[str, Items]:
    page = await session.get_or_create_cdp_session()
    send, sid = session.cdp_client.send, page.session_id
    tree = (await send.Page.getFrameTree(session_id=sid))["frameTree"]
    origins: set[str] = set()
    pending: list[Any] = [tree]
    while pending:
        node = pending.pop()
        origin = str(node["frame"].get("securityOrigin", ""))
        if urlsplit(origin).scheme in {"http", "https"}:
            origins.add(origin)
        pending.extend(node.get("childFrames", []))
    found: dict[str, Items] = {}
    await send.DOMStorage.enable(session_id=sid)
    for origin in origins:
        entries = await send.DOMStorage.getDOMStorageItems(
            params={"storageId": {"securityOrigin": origin, "isLocalStorage": True}},
            session_id=sid,
        )
        found[origin] = {name: value for name, value in entries["entries"]}
    return found
