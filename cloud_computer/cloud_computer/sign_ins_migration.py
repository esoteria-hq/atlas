"""Sign-ins older task profiles hold, carried into the saved sign-ins once, newest per site.

Before saved sign-ins, each task's Chrome profile kept its own logins. The first time the
service starts after the upgrade, every task profile on the data disk is read and what it holds
is merged into the store (`SignIns.carry_over`), which marks the carry-over done last; browsers
wait for it, two minutes at most, before their Chrome starts. A run stopped part-way leaves no
mark, so the next start reads every profile again, and the merge puts nothing in twice. A profile
that can't be read (its Chrome fails, or it takes over two minutes) is skipped and logged, and an
origin that doesn't open in time is left out, so one never keeps the rest from being carried.

Values are read by Chrome itself, a headless one on a copy of the profile's cookie database and
local storage: Chrome encrypts cookie values (on Linux with `--password-store=basic`, with its
own built-in key, so a copy decrypts as the original does) and only Chrome reads its
local-storage database. A local-storage origin is read by opening it with every request answered
by an empty page, so no site is reached and none of its scripts run; the origins tried are those
in the profile's history.

Newest is judged per site from what Chrome keeps at rest: a cookie's own last-change time in the
cookie database (columns Chrome doesn't encrypt), the newest of a site's cookies standing for
the site, and the whole site's cookies come from the profile that wins it; an origin's local
storage from the profile whose local-storage files changed last. A profile at rest keeps no
record of a sign-out, so a site signed out of in one task and still signed into in another
carries over signed in.
"""

import asyncio
import base64
import contextlib
import json
import logging
import shutil
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit

from cdp_use import CDPClient

from cloud_computer.chrome import Chrome
from cloud_computer.sign_ins import Cookie, Items, SignIns

_LOG = logging.getLogger(__name__)
# Chrome counts time in microseconds from 1601; the store in seconds from 1970.
_CHROME_EPOCH_SECONDS = 11644473600
# What the profile's copy needs for Chrome to read its cookies and local storage.
_COPIED = (
    "Local State",
    "Default/Cookies",
    "Default/Cookies-journal",
    "Default/Network/Cookies",
    "Default/Network/Cookies-journal",
    "Default/Local Storage",
)
# Nothing the copy's Chrome asks for leaves the machine: a proxy nothing listens on, loopback too.
_NO_NETWORK = ("--proxy-server=http://127.0.0.1:9", "--proxy-bypass-list=<-loopback>")
_EMPTY_PAGE = base64.b64encode(b"<!doctype html><title></title>").decode()
# Opening an answered page takes milliseconds; a loaded machine gets far longer.
_ORIGIN_SECONDS = 10.0
# A profile is read in seconds; one taking longer is skipped so the others still go in.
_PROFILE_SECONDS = 120.0
_READ_STORAGE = """(() => {
  if (document.readyState !== "complete") return null;
  const items = {};
  if (location.origin === %s)
    for (let i = 0; i < localStorage.length; i++)
      items[localStorage.key(i)] = localStorage.getItem(localStorage.key(i));
  return JSON.stringify({origin: location.origin, items});
})()"""


@dataclass(frozen=True)
class _ProfileSignIns:
    """What one old task profile holds, with when each part last changed (seconds since 1970)."""

    cookies: list[Cookie]
    sites: dict[str, float]
    origins: dict[str, Items]
    origins_changed: float


def start_carrying_over(data: Path, store: SignIns, *, chrome: Path | None) -> None:
    """Begin carrying older task profiles' sign-ins into `store` unless that is done; browsers
    wait on `store.carrying_over` before their Chrome starts. Call before any browser starts."""
    if not store.carried_over:
        store.carrying_over = asyncio.create_task(_carry_over(data, store, chrome))


async def _carry_over(data: Path, store: SignIns, chrome: Path | None) -> None:
    work = data / "sign-ins" / "carrying-over"
    try:
        profiles: list[_ProfileSignIns] = []
        for profile in _old_profiles(data):
            try:
                async with asyncio.timeout(_PROFILE_SECONDS):
                    profiles.append(await _read(profile, work, chrome))
            except Exception:  # noqa: BLE001 - one profile's failure leaves out only that one
                _LOG.warning("Sign-ins in %s weren't carried over; it is skipped.", profile)
        await store.carry_over(*_newest(profiles))
    except Exception:  # noqa: BLE001 - logged; the next start tries again
        _LOG.exception("Older sign-ins weren't carried over; the next start tries again.")
    finally:
        await asyncio.to_thread(shutil.rmtree, work, True)


def _old_profiles(data: Path) -> list[Path]:
    found = [data / "browser-profile", *sorted(data.glob("tasks/*/browser-profile"))]
    return [
        profile
        for profile in found
        if profile.is_dir() and not profile.is_symlink() and (profile / "Default").is_dir()
    ]


async def _read(profile: Path, work: Path, executable: Path | None) -> _ProfileSignIns:
    await asyncio.to_thread(_copy, profile, work)
    origins = await asyncio.to_thread(_visited_origins, profile / "Default" / "History")
    # Read before the copy's Chrome runs, which writes to the copy.
    changed, written = await asyncio.to_thread(_cookie_times, work)
    chrome = Chrome(work, headless=True, executable=executable, proxy_flags=_NO_NETWORK)
    try:
        await chrome.start()
        client = CDPClient(chrome.browser_socket)
        await client.start()
        try:
            cookies: list[Cookie] = [
                dict(cookie) for cookie in (await client.send.Storage.getCookies())["cookies"]
            ]
            stored = await _local_storage(client, origins)
        finally:
            await client.stop()
    finally:
        await chrome.close()
    return _ProfileSignIns(
        cookies=cookies,
        sites={
            _site(cookie["domain"]): changed.get(_site(cookie["domain"]), written)
            for cookie in cookies
        },
        origins=stored,
        origins_changed=_changed(profile / "Default" / "Local Storage"),
    )


def _copy(profile: Path, work: Path) -> None:
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(mode=0o700, parents=True)
    for name in _COPIED:
        source, copy = profile / name, work / name
        if source.is_symlink():
            continue
        copy.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, copy, symlinks=True)
        elif source.is_file():
            shutil.copy2(source, copy)


def _visited_origins(history: Path) -> list[str]:
    """Every web origin the profile's history holds a page of."""
    if not history.is_file() or history.is_symlink():
        return []
    try:
        with contextlib.closing(sqlite3.connect(f"file:{history}?immutable=1", uri=True)) as db:
            urls = [str(row[0]) for row in db.execute("SELECT url FROM urls")]
    except sqlite3.Error:
        return []
    origins = {
        f"{parsed.scheme}://{parsed.netloc}"
        for parsed in map(urlsplit, urls)
        if parsed.scheme in {"http", "https"} and parsed.netloc and "@" not in parsed.netloc
    }
    return sorted(origins)


async def _local_storage(client: CDPClient, origins: list[str]) -> dict[str, Items]:
    """Each origin's local storage, read on a page every request of which an empty page
    answers. An origin Chrome won't open (or sends elsewhere), or doesn't open in time, is left
    out."""
    target = await client.send.Target.createTarget(params={"url": "about:blank"})
    page = (
        await client.send.Target.attachToTarget(
            params={"targetId": target["targetId"], "flatten": True}
        )
    )["sessionId"]
    answering: set[asyncio.Task[Any]] = set()

    def answer(event: Any, session: str | None) -> None:
        # Called from the client's reader: an awaited send here would wait on itself.
        task = asyncio.get_running_loop().create_task(
            client.send.Fetch.fulfillRequest(
                params={
                    "requestId": event["requestId"],
                    "responseCode": 200,
                    "responseHeaders": [{"name": "Content-Type", "value": "text/html"}],
                    "body": _EMPTY_PAGE,
                },
                session_id=session,
            )
        )
        answering.add(task)
        task.add_done_callback(answering.discard)

    client.register.Fetch.requestPaused(answer)
    await client.send.Network.enable(session_id=page)
    await client.send.Network.setBypassServiceWorker(params={"bypass": True}, session_id=page)
    await client.send.Fetch.enable(params={"patterns": [{"urlPattern": "*"}]}, session_id=page)
    found: dict[str, Items] = {}
    for origin in origins:
        try:
            async with asyncio.timeout(_ORIGIN_SECONDS):
                opened = await client.send.Page.navigate(
                    params={"url": origin + "/"}, session_id=page
                )
                if "errorText" not in opened and (items := await _items_at(client, page, origin)):
                    found[origin] = items
        except TimeoutError:
            _LOG.warning("%s didn't open in time to read its local storage; left out.", origin)
    return found


async def _items_at(client: CDPClient, page: str, origin: str) -> Items:
    """The page's local storage once it has loaded; none when it landed on another origin."""
    while True:
        read = await client.send.Runtime.evaluate(
            params={"expression": _READ_STORAGE % json.dumps(origin), "returnByValue": True},
            session_id=page,
        )
        value = read["result"].get("value")
        if isinstance(value, str):
            shown = cast(dict[str, Any], json.loads(value))
            return cast(Items, shown["items"]) if shown["origin"] == origin else {}
        await asyncio.sleep(0.02)


def _cookie_times(work: Path) -> tuple[dict[str, float], float]:
    """When each site's cookies in the copy last changed, newest cookie standing for the site,
    and the cookie database's own time, for a site whose rows can't be read."""
    databases = (work / "Default/Network/Cookies", work / "Default/Cookies")
    database = next((path for path in databases if path.is_file()), None)
    if database is None:
        return {}, 0.0
    try:
        return _changed_by_site(database), database.stat().st_mtime
    except sqlite3.Error:
        return {}, database.stat().st_mtime


def _changed_by_site(database: Path) -> dict[str, float]:
    times: dict[str, float] = {}
    with contextlib.closing(sqlite3.connect(f"file:{database}?immutable=1", uri=True)) as db:
        columns = {str(row[1]) for row in db.execute("PRAGMA table_info(cookies)")}
        # A cookie written again keeps its creation time; Chrome 117 on also notes the change.
        changed = (
            "MAX(creation_utc, last_update_utc)" if "last_update_utc" in columns else "creation_utc"
        )
        query = f"SELECT host_key, MAX({changed}) FROM cookies GROUP BY host_key"
        for host, when in db.execute(query):
            seconds = int(when) / 1_000_000 - _CHROME_EPOCH_SECONDS
            times[_site(str(host))] = max(times.get(_site(str(host)), seconds), seconds)
    return times


def _changed(folder: Path) -> float:
    if not folder.is_dir():
        return 0.0
    return max((path.stat().st_mtime for path in folder.rglob("*") if path.is_file()), default=0.0)


def _site(domain: str) -> str:
    """A cookie's site: its domain, a host-only cookie and a domain-wide one alike."""
    return domain.lstrip(".")


def _newest(
    profiles: list[_ProfileSignIns],
) -> tuple[list[tuple[Cookie, float]], dict[str, tuple[Items, float]]]:
    """Each site's cookies from the profile that changed them last, and each origin's local
    storage from the profile whose local storage changed last."""
    sites: dict[str, tuple[float, int]] = {}
    origins: dict[str, tuple[Items, float]] = {}
    for index, profile in enumerate(profiles):
        for site, when in profile.sites.items():
            if site not in sites or when > sites[site][0]:
                sites[site] = (when, index)
        for origin, items in profile.origins.items():
            if origin not in origins or profile.origins_changed > origins[origin][1]:
                origins[origin] = (items, profile.origins_changed)
    cookies = [
        (cookie, sites[_site(cookie["domain"])][0])
        for index, profile in enumerate(profiles)
        for cookie in profile.cookies
        if sites[_site(cookie["domain"])][1] == index
    ]
    return cookies, origins
