"""A password manager fills a sign-in form itself; Atlas only sets it going and reads which fields
then hold a value.

Both 1Password and Bitwarden open their inline menu on a focused sign-in field with ArrowDown and
fill the login it offers first with Enter (their content scripts handle those keys). So the service
focuses the field the engine named, presses ArrowDown, then Enter, as a person at the keyboard
would; the manager chooses the login by the site it is on, and fills nothing on a site it holds no
login for, or while it is locked. Enter is pressed as a key alone, without the character that
submits a form, and Escape closes a menu that filled nothing: nothing is submitted.

What comes back is whether the form's username field and its password field hold a value. A filled
password field is then held as a private fill's is (`held_fills`): its value is read into the
service only so every answer can hide it, and the page can be read with it hidden and submitted
with its own sign-in button; it never leaves the cloud computer
(docs/adr/2026-10-29-password-managers-are-signed-in-once-for-every-task.md).
"""

import asyncio
import json

from cdp_use.cdp.input.commands import DispatchKeyEventParameters
from cdp_use.cdp.library import CDPLibrary
from pydantic import SecretStr

from cloud_computer.contracts_password_managers import ManagerFill, ManagerName
from cloud_computer.held_fills import HeldFills
from cloud_computer.private_fill import FIELD_HELPERS, FOCUS, UNMARK, MarkElement, UnloggedPage

_KEY = "manager-fill"
# Keys a person presses: (key, code, Windows key code).
_ARROW_DOWN = ("ArrowDown", "ArrowDown", 40)
_ENTER = ("Enter", "Enter", 13)
_ESCAPE = ("Escape", "Escape", 27)
# The inline menu shows after the field has the focus, and the fill lands after Enter.
_MENU_SECONDS = 0.8
_FILL_SECONDS = 3.0

# Whether the form (or page) of the field marked `key` has a username field and a password field
# holding a value; each filled password field is marked `<key>-password-<n>`, for its backend node.
_FILLED = (
    "(key) => {"
    + FIELD_HELPERS
    + """
  const field = marked(key);
  if (!field) return JSON.stringify({username: false, password: false, passwords: 0});
  const shown = (node) => node.getClientRects().length > 0;
  const inputs = [...(field.form || field.getRootNode()).querySelectorAll('input')].filter(shown);
  const holds = (node) => String(node.value || '').length > 0;
  const passwords = inputs.filter((node) => node.type === 'password' && holds(node));
  passwords.forEach((node, at) => node.setAttribute('data-atlas-fill', `${key}-password-${at}`));
  const names = /^(text|email|tel)$/i;
  return JSON.stringify({
    username: inputs.some((node) => names.test(node.type) && holds(node)),
    password: passwords.length > 0,
    passwords: passwords.length,
  });
}"""
)

# The value of the field marked `key`, read only to hide it from every answer.
_VALUE = (
    "(key) => {" + FIELD_HELPERS + " const field = marked(key); return field ? field.value : ''; }"
)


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
        return ManagerFill(manager=manager, username=False, password=False)
    with held.typing(target_id):
        try:
            if await tab.evaluate(FOCUS, _KEY, "keep") == "yes":
                await _press(send, session_id, _ARROW_DOWN)
                await asyncio.sleep(_MENU_SECONDS)
                await _press(send, session_id, _ENTER)
            filled = await _landed(tab)
            if filled.get("password"):
                for at in range(int(filled.get("passwords", 0))):
                    key = f"{_KEY}-password-{at}"
                    value = SecretStr(await tab.evaluate(_VALUE, key))
                    held.filled(target_id, await tab.backend_node(key), value)
            elif not filled.get("username"):
                await _press(send, session_id, _ESCAPE)
        finally:
            await tab.evaluate(UNMARK)
    return ManagerFill(
        manager=manager,
        username=bool(filled.get("username")),
        password=bool(filled.get("password")),
    )


async def _landed(tab: UnloggedPage) -> dict[str, int | bool]:
    """What the form holds once the manager's fill lands, or after a short wait for it."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + _FILL_SECONDS
    while True:
        filled: dict[str, int | bool] = json.loads(await tab.evaluate(_FILLED, _KEY) or "{}")
        if filled.get("password") or loop.time() >= deadline:
            return filled
        await asyncio.sleep(0.1)


async def _press(send: CDPLibrary, session_id: str, key: tuple[str, str, int]) -> None:
    name, code, number = key
    for kind in ("keyDown", "keyUp"):
        params: DispatchKeyEventParameters = {
            "type": kind,
            "key": name,
            "code": code,
            "windowsVirtualKeyCode": number,
            "nativeVirtualKeyCode": number,
        }
        await send.Input.dispatchKeyEvent(params=params, session_id=session_id)
