"""A password manager fills a sign-in form itself; Atlas only sets it going and reads which fields
then hold a value.

1Password and Bitwarden open their inline menu on a focused field with ArrowDown, fill with Enter.
A filled password field is held as a private fill's is
(docs/adr/2026-10-29-password-managers-are-signed-in-once-for-every-task.md).
"""

import asyncio
import json

from cdp_use.cdp.input.commands import DispatchKeyEventParameters
from cdp_use.cdp.library import CDPLibrary
from pydantic import SecretStr

from cloud_computer.contracts_password_managers import ManagerFill, ManagerName
from cloud_computer.held_fills import HeldFills
from cloud_computer.human_input import Key
from cloud_computer.page_scripts import called
from cloud_computer.private_fill import FOCUS, UNMARK, MarkElement, UnloggedPage

_KEY = "manager-fill"
_ARROW_DOWN = Key("ArrowDown", "ArrowDown", 40)
_ENTER = Key("Enter", "Enter", 13)
_ESCAPE = Key("Escape", "Escape", 27)
_MENU_SECONDS = 0.8
_FILL_SECONDS = 3.0

_IN_PAGE = ("private_fill.js", "manager_fill.js")
_FILLED = called("managerFilled", *_IN_PAGE)
_VALUE = called("markedValue", *_IN_PAGE)


async def fill(
    manager: ManagerName,
    ref: int,
    *,
    send: CDPLibrary,
    session_id: str,
    target_id: str,
    held: HeldFills,
    mark_element: MarkElement,
) -> ManagerFill:
    """Have `manager` fill the form whose field is the snapshot's numbered element `ref` on the page
    in Chrome target `target_id`; which kinds of field then hold a value. A filled password is
    recorded in `held`."""
    tab = UnloggedPage(send, session_id)
    found = json.loads(await mark_element(ref, _KEY) or "{}")
    if "kind" not in found:
        return ManagerFill(manager=manager, username=False, password=False, otp=False)
    with held.typing(target_id):
        try:
            if await tab.evaluate(FOCUS, _KEY, "keep") == "yes":
                await _press(send, session_id, _ARROW_DOWN)
                await asyncio.sleep(_MENU_SECONDS)
                await _press(send, session_id, _ENTER)
            filled = await _landed(tab)
            for kind, count_key in (("password", "passwords"), ("otp", "otps")):
                if filled.get(kind):
                    for at in range(int(filled.get(count_key, 0))):
                        key = f"{_KEY}-{kind}-{at}"
                        value = SecretStr(await tab.evaluate(_VALUE, key))
                        held.filled(target_id, await tab.backend_node(key), value)
            if not (filled.get("password") or filled.get("otp") or filled.get("username")):
                await _press(send, session_id, _ESCAPE)
        finally:
            await tab.evaluate(UNMARK)
    return ManagerFill(
        manager=manager,
        username=bool(filled.get("username")),
        password=bool(filled.get("password")),
        otp=bool(filled.get("otp")),
    )


async def _landed(tab: UnloggedPage) -> dict[str, int | bool]:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + _FILL_SECONDS
    while True:
        filled: dict[str, int | bool] = json.loads(await tab.evaluate(_FILLED, _KEY) or "{}")
        if filled.get("password") or filled.get("otp") or loop.time() >= deadline:
            return filled
        await asyncio.sleep(0.1)


async def _press(send: CDPLibrary, session_id: str, key: Key) -> None:
    for kind in ("keyDown", "keyUp"):
        params: DispatchKeyEventParameters = {
            "type": kind,
            "key": key.key,
            "code": key.code,
            "windowsVirtualKeyCode": key.number,
            "nativeVirtualKeyCode": key.number,
        }
        await send.Input.dispatchKeyEvent(params=params, session_id=session_id)
