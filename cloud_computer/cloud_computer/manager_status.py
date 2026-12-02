"""Whether a password manager in a task's Chrome is signed in, unlocked, and set to stay unlocked
for a browser started later, read from its own popup: its page is opened in a hidden tab (in no tab
strip, so not on the Screen), the few facts below are read from it, never its page's contents, and
the tab is closed.

Bitwarden's popup is open source and routes by its state: `#/lock` when signed in and locked,
`#/tabs/...` when unlocked, its sign-in and welcome pages when signed out. It stays unlocked for a
later browser only when the user set its vault timeout to Never: it then keeps its key in its own
chrome.storage.local, which the store carries (`password_managers`); only whether that setting is
"never" is read, as its own storage service writes it.

1Password's toolbar button opens its popup only while an account is signed in (its background sets
the popup to "" with none), and its popup marks the page `locked` in every view but Unlocked, whose
view draws its `bevel_ripples` symbol (Popup.tsx in 8.12). It never stays unlocked for a later
browser: it locks whenever its browser quits unless paired with its desktop app, which the cloud
computer doesn't run. See
`docs/adr/2026-10-29-password-managers-are-signed-in-once-for-every-task.md`.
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
# Whether Bitwarden's active account's vault timeout is "never": its storage service wraps every
# value as {__json__: true, value: <JSON>}; keys are `global_<state>_<key>` and
# `user_<id>_<state>_<key>` (Bitwarden 2026.10.1).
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
# 1Password's [signed in, unlocked], or null until its popup's view has arrived or while it says
# neither (its error view).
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
        # Chrome ends a hidden tab with the connection that made it, so closing the connection
        # closes the popup, an unlocked one included, even where `closeTarget` didn't get to.
        async with socket:
            chrome = _Protocol(socket)
            opened: list[str] = []
            try:
                async with asyncio.timeout(_SETTLE_SECONDS + 5):
                    return await _popup_reading(chrome, ext_id, read, opened)
            finally:
                # Outside the reading's deadline, so a reading that ran out still closes it.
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
    """Chrome's protocol on one socket of its own: a command's answer, events passed over."""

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
        """The value `expression` comes to in the page (awaited); KeyError if it threw."""
        answer = await self.send(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": True},
            session,
        )
        if "exceptionDetails" in answer:
            raise KeyError("the page's expression threw")
        return answer["result"].get("value")
