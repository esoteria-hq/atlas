"""A /ws method is declared once: its contract names it, joining the areas refuses a name declared
twice, and building the handlers refuses a method answered twice, not at all, or outside the
contract."""

from typing import Any

import pytest

from atlas.api.contracts.connection import PingParams, PingResult
from atlas.api.contracts.registry_types import MethodContract, by_name
from atlas.api.method_answers import (
    MethodAnswer,
    answered_by,
    answered_by_name,
    rpc,
    rpc_handler,
    rpc_of,
)
from atlas.api.ws import HANDLERS, METHODS, RpcConnection

PING = MethodContract("ping", PingParams, PingResult, "Check the socket.")
PONG = MethodContract("pong", PingParams, PingResult, "Check the socket back.")


async def ping(_connection: RpcConnection, _params: PingParams) -> PingResult:
    return PingResult()


def test_each_contract_is_found_by_the_name_it_declares() -> None:
    assert all(name == contract.name for name, contract in METHODS.items())
    assert by_name(PING) == {"ping": PING}


def test_a_name_declared_twice_is_refused_naming_it() -> None:
    again = MethodContract("ping", PingParams, PingResult, "Check the socket again.")
    with pytest.raises(ValueError, match="'ping' is declared twice") as refused:
        by_name(PING, again)
    assert "rpc(...)" in str(refused.value)  # it says where to look


def test_rpc_and_rpc_handler_derive_contract_from_annotations() -> None:
    answer = rpc("ping.derived", ping, "Derived ping.")
    assert answer.method == MethodContract("ping.derived", PingParams, PingResult, "Derived ping.")

    @rpc_handler("ping.decorated", "Decorated ping.")
    async def decorated(_connection: RpcConnection, _params: PingParams) -> PingResult:
        return PingResult()

    attached = rpc_of(decorated)
    assert attached.method == MethodContract(
        "ping.decorated", PingParams, PingResult, "Decorated ping."
    )


def test_every_method_in_the_contract_has_its_handler_by_name() -> None:
    assert set(HANDLERS) == set(METHODS)
    assert answered_by_name({"ping": PING}, [answered_by(PING, ping)]) == {"ping": ping}


@pytest.mark.parametrize(
    "methods,answers,refusal,fix",
    [
        (
            {"ping": PING},
            [answered_by(PING, ping), answered_by(PING, ping)],
            "answered twice: ping",
            "Keep one rpc(...)",
        ),
        (
            {"ping": PING, "pong": PONG},
            [answered_by(PING, ping)],
            "not answered: pong",
            "*_ANSWERS",
        ),
        (
            {"ping": PING},
            [answered_by(PING, ping), answered_by(PONG, ping)],
            "not in the contract: pong",
            "rpc(...)",
        ),
        (
            {"ping": PING},
            [answered_by(MethodContract("ping", PingParams, PingResult, "Stale."), ping)],
            "not in the contract: ping",
            "rpc(...)",
        ),
    ],
)
def test_a_method_answered_twice_not_at_all_or_outside_the_contract_is_refused_by_name(
    methods: dict[str, MethodContract[Any, Any]],
    answers: list[MethodAnswer],
    refusal: str,
    fix: str,
) -> None:
    with pytest.raises(ValueError, match=refusal) as refused:
        answered_by_name(methods, answers)
    assert fix in str(refused.value)  # it says what to do
