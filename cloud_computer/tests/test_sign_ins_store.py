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


def test_repeated_sub_hourly_held_heartbeats_still_persist_renewal_to_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    current = 1_800_000_000.0
    monkeypatch.setattr(time, "time", lambda: current)
    cookie = _cookie("active_session", "keep-me", session=True)
    key = cookie_key(cookie)
    store = SignIns(tmp_path)

    async def heartbeats() -> None:
        nonlocal current
        written = await store.write_back(Changes(cookies={key: CookieAt(cookie, 0)}))
        revision = written.cookie_revisions[key]
        for step in range(1, 5):
            current = 1_800_000_000.0 + step * 1800.0
            await store.write_back(Changes(held={key: revision}))

    asyncio.run(heartbeats())
    current = 1_800_000_000.0 + 7 * DAY + 1800.0

    assert _values(SignIns(tmp_path)) == {"active_session": "keep-me"}


def test_sign_ins_are_sealed_with_vault_key_and_never_clobbered_by_wrong_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import base64
    import secrets

    key_a = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    key_b = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    monkeypatch.setenv("ATLAS_VAULT_KEY", key_a)

    store = SignIns(tmp_path)
    cookie = _cookie("auth_token", "super-secret-session-value")
    asyncio.run(store.write_back(Changes(cookies={cookie_key(cookie): CookieAt(cookie, 0)})))

    raw_on_disk = (tmp_path / "sign-ins" / "sign-ins.json").read_text(encoding="utf-8")
    assert "super-secret-session-value" not in raw_on_disk
    envelope = json.loads(raw_on_disk)
    assert envelope["v"] == 1 and isinstance(envelope["sealed"], str)

    assert _values(SignIns(tmp_path)) == {"auth_token": "super-secret-session-value"}

    # Wrong key must not clobber the sealed file on disk.
    monkeypatch.setenv("ATLAS_VAULT_KEY", key_b)
    locked = SignIns(tmp_path)
    assert _values(locked) == {}
    other = _cookie("other", "should-not-overwrite")
    asyncio.run(locked.write_back(Changes(cookies={cookie_key(other): CookieAt(other, 0)})))
    assert (tmp_path / "sign-ins" / "sign-ins.json").read_text(encoding="utf-8") == raw_on_disk

    # Restoring the original key recovers the original sealed cookies.
    monkeypatch.setenv("ATLAS_VAULT_KEY", key_a)
    assert _values(SignIns(tmp_path)) == {"auth_token": "super-secret-session-value"}


def test_plain_sign_ins_auto_migrate_to_sealed_when_vault_key_arrives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import base64
    import secrets

    monkeypatch.delenv("ATLAS_VAULT_KEY", raising=False)
    plain_store = SignIns(tmp_path)
    cookie = _cookie("legacy_sid", "legacy-cookie-secret")
    asyncio.run(plain_store.write_back(Changes(cookies={cookie_key(cookie): CookieAt(cookie, 0)})))
    assert "legacy-cookie-secret" in (tmp_path / "sign-ins" / "sign-ins.json").read_text()

    key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    monkeypatch.setenv("ATLAS_VAULT_KEY", key)
    migrated = SignIns(tmp_path)
    assert _values(migrated) == {"legacy_sid": "legacy-cookie-secret"}
    assert "legacy-cookie-secret" not in (tmp_path / "sign-ins" / "sign-ins.json").read_text()
