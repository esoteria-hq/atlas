"""Password manager extension TOTP autofill: `manager_fill.fill` detects and redacts one-time
codes in `HeldFills` without requiring a password field."""

import json
from typing import Any

import pytest

from cloud_computer import manager_fill
from cloud_computer.held_fills import HeldFills

pytestmark = pytest.mark.anyio


class _FakeInput:
    def __init__(self) -> None:
        self.keys: list[str] = []

    async def dispatchKeyEvent(self, *, params: dict[str, Any], session_id: str) -> None:
        del session_id
        if params["type"] == "keyDown":
            self.keys.append(str(params["key"]))


class _FakeSend:
    def __init__(self) -> None:
        self.Input = _FakeInput()


class _FakeTab:
    def __init__(
        self,
        *,
        filled_payload: dict[str, int | bool],
        values: dict[str, str],
        nodes: dict[str, int],
    ) -> None:
        self._filled_payload = filled_payload
        self._values = values
        self._nodes = nodes
        self.unmarked = False

    async def evaluate(self, script: str, *args: str) -> str:
        if script == manager_fill.FOCUS:
            return "yes"
        if script == manager_fill._FILLED:  # pyright: ignore[reportPrivateUsage] - test stubs script
            return json.dumps(self._filled_payload)
        if script == manager_fill._VALUE:  # pyright: ignore[reportPrivateUsage] - test stubs script
            return self._values[args[0]]
        if script == manager_fill.UNMARK:
            self.unmarked = True
            return ""
        raise AssertionError(f"unexpected script: {script[:40]}")

    async def backend_node(self, key: str) -> int:
        return self._nodes[key]


async def test_manager_fill_detects_and_redacts_single_totp_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_tab = _FakeTab(
        filled_payload={
            "username": False,
            "password": False,
            "passwords": 0,
            "otp": True,
            "otps": 1,
        },
        values={"manager-fill-otp-0": "482910"},
        nodes={"manager-fill-otp-0": 901},
    )
    fake_send = _FakeSend()
    held = HeldFills()

    def _make_tab(_s: object, _sid: str) -> _FakeTab:
        return fake_tab

    monkeypatch.setattr(manager_fill, "UnloggedPage", _make_tab)
    monkeypatch.setattr(manager_fill, "_MENU_SECONDS", 0.0)

    async def mark_element(_ref: int, _key: str) -> str:
        return json.dumps({"kind": "input"})

    try:
        result = await manager_fill.fill(
            "1password",
            7,
            send=fake_send,  # pyright: ignore[reportArgumentType] - minimal CDP stub for test
            session_id="sess-1",
            target_id="tab-1",
            held=held,
            mark_element=mark_element,
        )

        assert result.manager == "1password"
        assert result.username is False
        assert result.password is False
        assert result.otp is True
        assert fake_send.Input.keys == ["ArrowDown", "Enter"]
        assert fake_tab.unmarked is True
        assert held.owned("tab-1") == frozenset({901})
        assert held.secrets("tab-1") == ["482910"]
    finally:
        held.close()


async def test_manager_fill_redacts_split_six_box_totp_codes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    digits = "654321"
    fake_tab = _FakeTab(
        filled_payload={
            "username": False,
            "password": False,
            "passwords": 0,
            "otp": True,
            "otps": 6,
        },
        values={f"manager-fill-otp-{i}": digits[i] for i in range(6)},
        nodes={f"manager-fill-otp-{i}": 500 + i for i in range(6)},
    )
    fake_send = _FakeSend()
    held = HeldFills()

    def _make_tab(_s: object, _sid: str) -> _FakeTab:
        return fake_tab

    monkeypatch.setattr(manager_fill, "UnloggedPage", _make_tab)
    monkeypatch.setattr(manager_fill, "_MENU_SECONDS", 0.0)

    async def mark_element(_ref: int, _key: str) -> str:
        return json.dumps({"kind": "input"})

    try:
        result = await manager_fill.fill(
            "bitwarden",
            11,
            send=fake_send,  # pyright: ignore[reportArgumentType] - minimal CDP stub for test
            session_id="sess-2",
            target_id="tab-2",
            held=held,
            mark_element=mark_element,
        )

        assert result.otp is True
        assert held.owned("tab-2") == frozenset(range(500, 506))
        assert held.secrets("tab-2") == list(digits)
    finally:
        held.close()
