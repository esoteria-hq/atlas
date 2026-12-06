"""Whether a password manager in a task's Chrome is signed in, unlocked, and set to stay unlocked
for a browser started later, read from its own popup: its page is opened in a hidden tab (in no tab
strip, so not on the Screen), the few facts below are read from it, never its page's contents, and
the tab is closed.

Bitwarden stays unlocked for a later browser only with its vault timeout set to Never; 1Password
never does without its desktop app
(docs/adr/2026-10-29-password-managers-are-signed-in-once-for-every-task.md).
"""

import asyncio
import contextlib
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, cast

import websockets


@dataclass(frozen=True)
class Reading:
    """What a manager says of itself; None where it didn't say."""

    connected: bool | None
    unlocked: bool | None
    stays_unlocked: bool | None


NOT_SAID = Reading(None, None, None)
NOT_LOADED = Reading(False, False, False)

# Where Bitwarden's popup settles, and what that says (connected, unlocked).
BITWARDEN_ROUTES: tuple[tuple[str, bool, bool], ...] = (
    ("#/lock", True, False),
    ("#/tabs/", True, True),
    ("#/login", False, False),
    ("#/home", False, False),
    ("#/intro-carousel", False, False),
    ("#/signup", False, False),
)
# Bitwarden's storage wraps each value as {__json__: true, value: <JSON>} (Bitwarden 2026.10.1).
_BITWARDEN_NEVER_LOCKS = """(async () => {
  const read = async (key) => {
    let value = (await chrome.storage.local.get(key))[key];
    if (value && value.__json__ === true && typeof value.value === "string") {
      value = JSON.parse(value.value);
    }
    return value;
  };
  const user = await read("global_account_activeAccountId");
  if (typeof user !== "string") return false;
  return (await read(`user_${user}_vaultTimeoutSettings_vaultTimeout`)) === "never";
})()"""
# 1Password's [signed in, unlocked], or null until its popup's view arrives or in its error view.
_ONE_PASSWORD = """(async () => {
  const root = document.getElementById("root");
  if (!root || !root.firstElementChild || document.querySelector(".loadingConfig")) return null;
  const locked = document.documentElement.classList.contains("locked");
  if (!locked && !document.getElementById("bevel_ripples")) return null;
  const popup = await chrome.action.getPopup({});
  return [popup.endsWith("popup/index.html"), !locked];
})()"""
_POPUP = "popup/index.html"
_SETTLE_SECONDS = 8.0
_CLOSE_SECONDS = 5.0


async def probe(browser_socket: str, name: str, ext_id: str) -> Reading:
    """What manager `name` (extension `ext_id`) says of itself in the Chrome whose remote-control
    socket is `browser_socket`; NOT_SAID when it doesn't say in time."""
    read = _READERS.get(name)
    if read is None:
        return NOT_SAID
    with contextlib.suppress(OSError, websockets.WebSocketException, TimeoutError, KeyError):
        async with asyncio.timeout(_CLOSE_SECONDS):
            socket = await websockets.connect(browser_socket, max_size=None)
        # Chrome ends a hidden tab with the connection that made it.
        async with socket:
            chrome = _Protocol(socket)
            opened: list[str] = []
            try:
                async with asyncio.timeout(_SETTLE_SECONDS + 5):
                    return await _popup_reading(chrome, ext_id, read, opened)
            finally:
                with contextlib.suppress(Exception):
                    async with asyncio.timeout(_CLOSE_SECONDS):
                        for target in opened:
                            await chrome.send("Target.closeTarget", {"targetId": target})
    return NOT_SAID


async def _popup_reading(
    chrome: "_Protocol", ext_id: str, read: "_Reader", opened: list[str]
) -> Reading:
    created = await chrome.send(
        "Target.createTarget",
        {"url": f"chrome-extension://{ext_id}/{_POPUP}", "hidden": True, "background": True},
    )
    opened.append(created["targetId"])
    attached = await chrome.send(
        "Target.attachToTarget", {"targetId": created["targetId"], "flatten": True}
    )
    return await _settled(chrome, attached["sessionId"], read)


type _Reader = Callable[["_Protocol", str], Awaitable[Reading | None]]


async def _settled(chrome: "_Protocol", session: str, read: _Reader) -> Reading:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + _SETTLE_SECONDS
    while loop.time() < deadline:
        with contextlib.suppress(KeyError):
            reading = await read(chrome, session)
            if reading is not None:
                return reading
        await asyncio.sleep(0.1)
    return NOT_SAID


async def _bitwarden(chrome: "_Protocol", session: str) -> Reading | None:
    route = str(await chrome.evaluate(session, "location.hash"))
    for begins, connected, unlocked in BITWARDEN_ROUTES:
        if route.startswith(begins):
            never_locks = connected and await chrome.evaluate(session, _BITWARDEN_NEVER_LOCKS)
            return Reading(connected, unlocked, never_locks is True)
    return None


async def _one_password(chrome: "_Protocol", session: str) -> Reading | None:
    said = await chrome.evaluate(session, _ONE_PASSWORD)
    if not isinstance(said, list) or len(facts := cast(list[object], said)) != 2:
        return None
    signed_in, unlocked = facts
    return Reading(signed_in is True, signed_in is True and unlocked is True, False)


_READERS: dict[str, _Reader] = {"bitwarden": _bitwarden, "1password": _one_password}


class _Protocol:
    def __init__(self, socket: websockets.ClientConnection) -> None:
        self._socket, self._number = socket, 0

    async def send(
        self, method: str, params: dict[str, Any], session: str | None = None
    ) -> dict[str, Any]:
        self._number += 1
        asked: dict[str, Any] = {"id": self._number, "method": method, "params": params}
        if session:
            asked["sessionId"] = session
        await self._socket.send(json.dumps(asked))
        while (answer := json.loads(await self._socket.recv())).get("id") != self._number:
            pass
        if "error" in answer:
            raise KeyError(str(answer["error"]))
        return answer["result"]

    async def evaluate(self, session: str, expression: str) -> object:
        answer = await self.send(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": True},
            session,
        )
        if "exceptionDetails" in answer:
            raise KeyError("the page's expression threw")
        return answer["result"].get("value")
