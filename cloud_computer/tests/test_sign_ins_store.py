"""The saved sign-ins store on disk: writes given up on part-way, and session cookies' life."""

import asyncio
import contextlib
import json
import time
from pathlib import Path

import pytest

from cloud_computer.sign_ins import Changes, Cookie, CookieAt, SignIns, cookie_key

DAY = 86400.0


def _cookie(name: str, value: str, *, session: bool = False) -> Cookie:
    lasts = {"session": True, "expires": -1} if session else {"expires": time.time() + DAY}
    return {"name": name, "domain": "portal.example", "path": "/", "value": value, **lasts}


def _values(store: SignIns) -> dict[str, str]:
    return {
        stored.cookie["name"]: stored.cookie["value"]
        for stored in store.saved().cookies.values()
        if stored.cookie is not None
    }


def test_writes_given_up_on_part_way_still_land_whole_and_in_order(tmp_path: Path) -> None:
    async def write_and_give_up() -> SignIns:
        store = SignIns(tmp_path)
        for value in range(40):
            cookie = _cookie("session", str(value))
            key = cookie_key(cookie)
            seen = store.saved().cookies.get(key, CookieAt(None, 0)).revision
            writing = asyncio.create_task(
                store.write_back(Changes(cookies={key: CookieAt(cookie, seen)}))
            )
            for _ in range(value % 4):
                await asyncio.sleep(0)
            writing.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await writing
            other = _cookie(f"other-{value}", "kept")
            await store.write_back(Changes(cookies={cookie_key(other): CookieAt(other, 0)}))
        return store

    written = asyncio.run(write_and_give_up())

    assert _values(SignIns(tmp_path)) == _values(written)
    assert sorted(path.name for path in (tmp_path / "sign-ins").iterdir()) == ["sign-ins.json"]


def test_a_session_cookie_no_running_browser_has_held_for_a_week_is_dropped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = time.time()
    held, unheld, new = (_cookie(name, "v", session=True) for name in ("held", "unheld", "new"))
    folder = tmp_path / "sign-ins"
    folder.mkdir(mode=0o700)
    (folder / "sign-ins.json").write_text(
        json.dumps(
            {
                "cookies": {
                    cookie_key(held): {"cookie": held, "changed": now - 6 * DAY},
                    cookie_key(unheld): {"cookie": unheld, "changed": now - 6 * DAY},
                    cookie_key(new): {"cookie": new, "changed": now},
                }
            }
        )
    )

    async def a_browser_holds(cookie: Cookie) -> None:
        await SignIns(tmp_path).write_back(Changes(held={cookie_key(cookie): 0}))

    asyncio.run(a_browser_holds(held))
    monkeypatch.setattr(time, "time", lambda: now + 2 * DAY)

    assert _values(SignIns(tmp_path)) == {"held": "v", "new": "v"}
