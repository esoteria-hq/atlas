"""A /ws method bound to the handler that answers it: each area's handler module lists its answers
(`answered_by(contract, handler)`), and ws.HANDLERS is built from them by `answered_by_name`; and
what a handler leaves to run once its answer is sent (`after_the_answer`)."""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable, Iterable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast
from weakref import WeakKeyDictionary

from pydantic import BaseModel

from atlas.api.contracts.registry_types import MethodContract

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

type Handler = Callable[[RpcConnection, Any], Awaitable[BaseModel]]

_AFTER: ContextVar[list[Callable[[], None]] | None] = ContextVar("after_the_answer", default=None)
_DECORATED_RPCS: WeakKeyDictionary[Callable[..., Any], MethodAnswer] = WeakKeyDictionary()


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


def _model_from_annotation(fn: Callable[..., Any], raw: Any, label: str) -> type[BaseModel]:
    """Resolve a Pydantic BaseModel annotation from `fn`'s globals without evaluating code."""
    value: Any = raw
    if isinstance(raw, str):
        parts = raw.strip().split(".")
        value = fn.__globals__.get(parts[0])
        for part in parts[1:]:
            value = getattr(value, part, None)
    if not (isinstance(value, type) and issubclass(value, BaseModel)):
        raise TypeError(
            f"{fn.__module__}.{fn.__qualname__}: {label} annotation must be a BaseModel, "
            f"got {raw!r}"
        )
    return value


def rpc[P: BaseModel, R: BaseModel](
    name: str,
    handler: Callable[[RpcConnection, P], Awaitable[R]],
    doc: str = "",
    *,
    params: type[P] | None = None,
) -> MethodAnswer:
    """Declare and bind one /ws RPC method from its handler's type annotations.

    `params` may narrow the wire model to a subclass of the handler's parameter type (for example,
    a `*ChangeParams` subclass that adds `request_key`).
    """
    sig = inspect.signature(handler)
    parameters = list(sig.parameters.values())
    if len(parameters) < 2:
        raise TypeError(
            f"{name}: RPC handler {handler.__qualname__} must take (connection, params)"
        )
    params_model = params or _model_from_annotation(handler, parameters[1].annotation, "params")
    result_model = _model_from_annotation(handler, sig.return_annotation, "return")
    contract = MethodContract(
        name,
        cast("type[P]", params_model),
        cast("type[R]", result_model),
        doc or inspect.cleandoc(handler.__doc__ or ""),
    )
    return MethodAnswer(contract, handler)


def rpc_handler(
    name: str,
    doc: str = "",
    *,
    params: type[BaseModel] | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorator binding a `MethodAnswer` directly to an RPC handler function (`rpc_of(fn)`)."""

    def decorate[F: Callable[..., Any]](handler: F) -> F:
        _DECORATED_RPCS[handler] = rpc(name, handler, doc, params=params)
        return handler

    return decorate


def rpc_of(handler: Callable[..., Any]) -> MethodAnswer:
    """Return the `MethodAnswer` attached by `@rpc_handler`."""
    answer = _DECORATED_RPCS.get(handler)
    if answer is None:
        raise TypeError(f"{handler.__qualname__} is not decorated with @rpc_handler")
    return answer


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
    `methods`."""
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
        ("answered twice", twice, "Keep one rpc(...) declaration for each method."),
        (
            "not in the contract",
            unknown,
            "Register each method with rpc(...) in its handler module's *_ANSWERS tuple.",
        ),
        (
            "not answered",
            unanswered,
            "Answer each with rpc(...) in its handler module's *_ANSWERS tuple; a new area's tuple"
            " joins area_handlers.py.",
        ),
    ):
        if names:
            raise ValueError(f"Methods {words}: {', '.join(sorted(names))}. {fix}")
    return handlers
