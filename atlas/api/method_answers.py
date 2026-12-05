"""A /ws method bound to the handler that answers it: each area's handler module lists its answers
(`answered_by(contract, handler)`), and ws.HANDLERS is built from them by `answered_by_name`; and
what a handler leaves to run once its answer is sent (`after_the_answer`)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from atlas.api.contracts.registry_types import MethodContract

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

type Handler = Callable[[RpcConnection, Any], Awaitable[BaseModel]]

# What runs once the request being answered has its answer sent; None outside a request.
_AFTER: ContextVar[list[Callable[[], None]] | None] = ContextVar("after_the_answer", default=None)


def answering() -> list[Callable[[], None]]:
    """Begin answering a request, in the task that sends its answer: returns what its handler
    leaves to run once the answer is sent, for the sender to run then."""
    after: list[Callable[[], None]] = []
    _AFTER.set(after)
    return after


def after_the_answer(then: Callable[[], None]) -> None:
    """Run `then` once the request being answered has its answer sent, so an event it causes
    follows the answer, whether or not the request is carried out under its request key (in a task
    of its own); at once outside a request."""
    after = _AFTER.get()
    if after is None:
        then()
    else:
        after.append(then)


@dataclass(frozen=True)
class MethodAnswer:
    method: MethodContract[Any, Any]
    handler: Handler


def answered_by[P: BaseModel, R: BaseModel](
    method: MethodContract[P, R], handler: Callable[[RpcConnection, P], Awaitable[R]]
) -> MethodAnswer:
    """The handler that answers `method`. Type checking fails a handler that takes other params
    than the method's, or answers another result."""
    return MethodAnswer(method, handler)


def answered_by_name(
    methods: Mapping[str, MethodContract[Any, Any]], answers: Iterable[MethodAnswer]
) -> dict[str, Handler]:
    """Each method's handler by its name. Raises, naming the methods, when a method is answered
    twice, a method in `methods` is unanswered, or an answer's contract is not the one in
    `methods` (an area's tuple left it out)."""
    handlers: dict[str, Handler] = {}
    twice: set[str] = set()
    unknown: set[str] = set()
    for each in answers:
        name = each.method.name
        if name in handlers:
            twice.add(name)
        if methods.get(name) is not each.method:
            unknown.add(name)
        handlers[name] = each.handler
    unanswered = set(methods) - set(handlers)
    for words, names, fix in (
        ("answered twice", twice, "Keep one answered_by for each, in one handler module."),
        (
            "not in the contract",
            unknown,
            "Declare each in its area's contracts/registry_<area>.py and list it in that file's"
            " tuple, or drop its answered_by.",
        ),
        (
            "not answered",
            unanswered,
            "Answer each with answered_by(contract, handler) in its handler module's *_ANSWERS"
            " tuple; a new area's tuple joins area_handlers.py.",
        ),
    ):
        if names:
            raise ValueError(f"Methods {words}: {', '.join(sorted(names))}. {fix}")
    return handlers
