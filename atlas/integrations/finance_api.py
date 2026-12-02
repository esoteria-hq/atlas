"""A finance provider reached through its own REST API, as the rep (Stripe, QuickBooks, Xero): the
counterpart of `finance_mcp.FinanceMcp`, behind the same `Finance` clients, catalogue, tools and
Finance cards. Each call is one action of its catalogue, refused as
`not_allowed` before any request when the catalogue doesn't name it.

An action's `call` is "METHOD /path", its `{placeholders}` filled from the server's arguments
(each id quoted, so it never leaves the path) and the rest sent as its query or body; an action
taking more than one request (Stripe's invoice made, then its lines added) has `steps` instead.
Every request waits its turn under the provider's limits (`pace`, by its endpoint), and is sent
the provider's own way (`send`: its auth, encoding and refusals as ProviderError). A change is
given `once`, the Finance card's id: each of its requests carries a key made from it and the
request's place in the call, so the provider can tell a request sent again (Atlas waiting out a
busy answer and trying again) from a new one, and does it once. Where the account a request is in
differs by connection (QuickBooks' company address, Xero's organisation), each request is given it
(`at`). A provider limiting how many requests are in flight at once (Xero) says how many
(`at_once`).
"""

import itertools
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

import httpx

from atlas.crm_account import CrmAccount
from atlas.integrations.errors import ProviderError
from atlas.integrations.finance_catalogue import Catalogue
from atlas.integrations.limits import Limit
from atlas.integrations.url_parts import segment

type Json = dict[str, Any]


@dataclass(frozen=True)
class Request:
    """One request to the provider's API."""

    method: str
    # Under the API's address, ids filled in: "/v1/invoices/in_1/send".
    path: str
    # Its query (GET, DELETE) or body (POST), in the provider's names; nested as the provider
    # nests them.
    params: Json = field(default_factory=dict[str, Any])
    # Its endpoint as the catalogue writes it ("GET /v1/customers/search"), which the provider's
    # limits count by.
    endpoint: str = ""
    # Which account it is in, when that differs by connection, the provider's way: QuickBooks'
    # company address (the connection's `crm.address`), Xero's organisation's tenant id (its
    # `crm.id`); empty where the API has one account.
    at: str = ""


type Send = Callable[[Request], Awaitable[Json]]
# An action taking more than one request: given a way to send each and the server's arguments,
# what the action answers.
type Steps = Callable[[Send, Json], Awaitable[Json]]


class Wire(Protocol):
    """One request to the provider, as the rep with `token`: its auth, encoding, a POST's key for
    `once` (None: none) and its refusals read into ProviderError. Raises ProviderError, httpx
    errors when the provider doesn't answer."""

    def __call__(
        self, http: httpx.AsyncClient, token: str, request: Request, *, once: str | None
    ) -> Awaitable[Json]: ...


@dataclass(frozen=True)
class FinanceApi:
    # The provider as Atlas names it, and as the rep knows it: "stripe", "Stripe".
    provider: str
    name: str
    catalogue: Catalogue
    send: Wire
    # The provider's answer with its amounts in Atlas's money shape.
    money: Callable[[Json], Json]
    # Its published request limits, per account.
    limits: tuple[Limit, ...] = ()
    # The actions taking more than one request, by name.
    steps: Mapping[str, Steps] = field(default_factory=dict[str, Steps])
    # Where a request goes in the connection's account (`Request.at`), from the account the
    # connection keeps; by default its API address.
    at: Callable[[CrmAccount], str] = lambda account: account.address
    # The most of its requests in flight at once for one account; None: no such limit.
    at_once: int | None = None

    async def call(
        self,
        http: httpx.AsyncClient,
        token: str,
        action: str,
        arguments: Json,
        *,
        pace: Callable[[str], Awaitable[None]],
        once: str | None = None,
        at: str = "",
    ) -> Json:
        """The catalogue's `action` with `arguments` (in Atlas's names), as the rep: what the
        provider answered as the action reads it, its amounts as Atlas's money. `pace(endpoint)`
        waits each request's turn; `once` makes a change's keys; `at` is which account each
        request is in, when that differs by connection. Raises ProviderError
        (`not_allowed` for an action off the catalogue, before any request), httpx errors when
        the provider doesn't answer."""
        allowed = self.catalogue.action(action)
        if allowed is None:
            raise ProviderError("not_allowed", f"Atlas never calls {self.name}'s {action}.")
        places = itertools.count(1)

        async def send(request: Request) -> Json:
            await pace(request.endpoint)
            key = f"atlas-{once}-{next(places)}" if once else None
            return await self.send(http, token, replace(request, at=at), once=key)

        given = allowed.server_arguments(arguments)
        steps = self.steps.get(action)
        answer = await (steps(send, given) if steps else send(request_of(allowed.call, given)))
        return self.money(allowed.answer(arguments, answer))


def request_of(call: str, arguments: Json) -> Request:
    """The request "METHOD /path/{name}" makes of `arguments`: each placeholder filled with its
    argument, quoted whole, and the others as its params. Raises ProviderError for an empty id or
    one of dots alone."""
    method, path = call.split(" ", 1)
    params = dict(arguments)
    filled = path
    for name in _placeholders(path):
        filled = filled.replace("{" + name + "}", segment(str(params.pop(name, ""))))
    return Request(method, filled, params, call)


def _placeholders(path: str) -> list[str]:
    return [part[1:-1] for part in path.split("/") if part.startswith("{") and part.endswith("}")]
