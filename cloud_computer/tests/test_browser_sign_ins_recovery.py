"""Recovery when an unscripted tab closes while seeding saved localStorage."""

import asyncio
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from cloud_computer.browser_sign_ins import BrowserSignIns
from cloud_computer.browser_startup import ReadySession
from cloud_computer.sign_ins import Changes, ItemsAt, SignIns

ORIGIN = "https://app.example"


def _ignore_callback(_cb: Any) -> None:
    return None


def _ignore_event(*_args: Any, **_kwargs: Any) -> None:
    return None


class _FakeCDP:
    def __init__(self, *, fail_sessions: set[str]) -> None:
        self.fail_sessions = fail_sessions
        self.navigated: Callable[[Any, str | None], None] | None = None
        self.storage_updated: Callable[[Any, str | None], None] | None = None
        self.storage: dict[str, dict[str, str]] = {}
        self.scripts: dict[str, str] = {}
        self.removed_scripts: list[str] = []
        self._next_script = 0
        self.register = SimpleNamespace(
            Page=SimpleNamespace(frameNavigated=self._on_navigated),
            DOMStorage=SimpleNamespace(
                domStorageItemAdded=_ignore_callback,
                domStorageItemUpdated=self._on_storage_updated,
                domStorageItemRemoved=_ignore_callback,
                domStorageItemsCleared=_ignore_callback,
            ),
        )
        self.send = SimpleNamespace(
            DOMStorage=SimpleNamespace(
                enable=self._dom_enable,
                clear=self._dom_clear,
                setDOMStorageItem=self._dom_set,
                getDOMStorageItems=self._dom_get,
            ),
            Page=SimpleNamespace(
                addScriptToEvaluateOnNewDocument=self._add_script,
                removeScriptToEvaluateOnNewDocument=self._remove_script,
                getFrameTree=self._get_frame_tree,
            ),
        )

    def _on_navigated(self, callback: Callable[[Any, str | None], None]) -> None:
        self.navigated = callback

    def _on_storage_updated(self, callback: Callable[[Any, str | None], None]) -> None:
        self.storage_updated = callback

    async def _dom_enable(self, *, session_id: str) -> None:
        if session_id in self.fail_sessions:
            raise RuntimeError(f"Target closed for {session_id}")

    async def _dom_clear(self, *, params: dict[str, Any], session_id: str) -> None:
        if session_id in self.fail_sessions:
            raise RuntimeError(f"Target closed for {session_id}")
        origin = str(params["storageId"]["securityOrigin"])
        self.storage[origin] = {}

    async def _dom_set(self, *, params: dict[str, Any], session_id: str) -> None:
        if session_id in self.fail_sessions:
            raise RuntimeError(f"Target closed for {session_id}")
        origin = str(params["storageId"]["securityOrigin"])
        self.storage.setdefault(origin, {})[str(params["key"])] = str(params["value"])

    async def _dom_get(self, *, params: dict[str, Any], session_id: str) -> dict[str, Any]:
        del session_id
        origin = str(params["storageId"]["securityOrigin"])
        return {"entries": list(self.storage.get(origin, {}).items())}

    async def _add_script(self, *, params: dict[str, Any], session_id: str) -> dict[str, str]:
        if session_id in self.fail_sessions:
            raise RuntimeError(f"Target closed for {session_id}")
        self._next_script += 1
        identifier = f"script-{self._next_script}"
        self.scripts[identifier] = str(params["source"])
        return {"identifier": identifier}

    async def _remove_script(self, *, params: dict[str, Any], session_id: str) -> None:
        del session_id
        identifier = str(params["identifier"])
        self.scripts.pop(identifier, None)
        self.removed_scripts.append(identifier)

    async def _get_frame_tree(self, *, session_id: str) -> dict[str, Any]:
        del session_id
        return {
            "frameTree": {
                "frame": {"securityOrigin": ORIGIN},
                "childFrames": [],
            }
        }


class _FakeSession:
    def __init__(self, cdp: _FakeCDP) -> None:
        self.cdp_client = cdp
        self.event_bus = SimpleNamespace(on=_ignore_event)
        self.session_manager = None

    async def _cdp_get_cookies(self) -> list[dict[str, Any]]:
        return []

    async def get_or_create_cdp_session(
        self, target_id: str = "tab-1", *, focus: bool = True
    ) -> Any:
        del focus
        return SimpleNamespace(target_id=target_id, session_id=f"sid-{target_id}")


def test_transient_cdp_failure_in_unscripted_navigation_does_not_stick_origin_settling(
    tmp_path: Path,
) -> None:
    async def scenario() -> dict[str, str]:
        store = SignIns(tmp_path)
        await store.write_back(Changes(origins={ORIGIN: ItemsAt({"token": "initial"}, 0)}))
        cdp = _FakeCDP(fail_sessions={"sid-popup"})
        session = cast(ReadySession, _FakeSession(cdp))
        sign_ins = BrowserSignIns(store)
        await sign_ins.load(session)

        assert cdp.navigated is not None
        assert cdp.storage_updated is not None

        cdp.navigated({"frame": {"id": "popup", "securityOrigin": ORIGIN}}, "sid-popup")
        await asyncio.gather(*list(sign_ins._following))  # pyright: ignore[reportPrivateUsage] - wait for navigation follow task

        await sign_ins.save(session, closing=False, longest=5.0)
        assert store.saved().origins[ORIGIN].items == {"token": "initial"}

        cdp.navigated({"frame": {"id": "tab-2", "securityOrigin": ORIGIN}}, "sid-tab-2")
        await asyncio.gather(*list(sign_ins._following))  # pyright: ignore[reportPrivateUsage] - wait for navigation follow task
        assert cdp.storage[ORIGIN] == {"token": "initial"}

        cdp.storage[ORIGIN]["token"] = "refreshed"
        cdp.storage_updated(
            {
                "storageId": {"securityOrigin": ORIGIN, "isLocalStorage": True},
                "key": "token",
                "newValue": "refreshed",
            },
            "sid-tab-2",
        )
        await sign_ins.save(session, closing=True, longest=5.0)
        return store.saved().origins[ORIGIN].items

    assert asyncio.run(scenario()) == {"token": "refreshed"}
