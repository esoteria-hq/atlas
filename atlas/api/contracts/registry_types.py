"""Method and event contract descriptors shared by registry modules: a method's contract names the
method, and an area lists its contracts in a tuple that `by_name` joins."""

from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from pydantic import BaseModel

Params = TypeVar("Params", bound=BaseModel)
Result = TypeVar("Result", bound=BaseModel)


@dataclass(frozen=True)
class MethodContract(Generic[Params, Result]):  # noqa: UP046 - kept invariant: PEP 695 makes a frozen dataclass covariant, so pyright would pass a handler answering another Result (method_answers.answer)
    name: str
    params: type[Params]
    result: type[Result]
    doc: str


@dataclass(frozen=True)
class EventContract:
    payload: type[BaseModel]
    doc: str


def by_name(*contracts: MethodContract[Any, Any]) -> dict[str, MethodContract[Any, Any]]:
    """Each contract by its method's name. A name declared twice raises, naming it."""
    methods: dict[str, MethodContract[Any, Any]] = {}
    for contract in contracts:
        if contract.name in methods:
            raise ValueError(
                f"The method {contract.name!r} is declared twice: keep one declaration, in its"
                " area's contracts/registry_<area>.py."
            )
        methods[contract.name] = contract
    return methods
