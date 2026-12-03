"""A tool's target: how a call finds which of the user's accounts it acts through, from its
arguments, declared where the tool registers (`register(target=...)`). The permission gate finds
it once, before the call runs (`connector_actions.call_actions`); a call it binds to one account
keeps what was found (`ToolContext.target`), and the handler takes that (`Target.of`) instead of
searching again, so the level that applies, the account its card names (Auto Review's account
line) and the account acted through are one. What is kept is the account's id and the search's
other findings, never its `Reach`: the handler makes the `Reach` for that id from its own context,
whose guards a `Reach` carries."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import cast

from atlas.connections.reach import NotConnected, Reach, reach_bound
from atlas.tools.account_actions import CallAction, ConnectorAction
from atlas.tools.connected import reachable_from, using
from atlas.tools.registry import (
    Account,
    JsonObject,
    Targeted,
    ToolContext,
    drafts_of,
    effects,
    needs_of,
    row_of,
)


def tool_action(name: str) -> ConnectorAction | None:
    """The action a call of the tool named `name` is on its account's page, as its row reads;
    None for a tool with no row there."""
    words = row_of(name)
    if words is None:
        return None
    label, effect = words
    return ConnectorAction(
        name,
        label,
        effect,
        makes_drafts=drafts_of(name) is not None,
        always_asks=effects(name).always_asks,
    )


@dataclass(frozen=True)
class Found[T]:
    """What a tool's search found: the accounts the call acts through (one for a call that acts,
    every candidate for a read), and what else it found that the handler uses (`data`: Slack's
    conversation, a CRM record's link), which holds no `Reach`."""

    reaches: list[Reach]
    data: T

    @property
    def reach(self) -> Reach:
        return self.reaches[0]


# The tool's own search: what it found, or None when there is nothing to search in (the handler
# says why); raises the tool's own errors.
type Find[T] = Callable[[JsonObject, ToolContext], Awaitable[Found[T] | None]]
# The words the gate refuses a call with for an error of the search's; None lets it raise.
type Why = Callable[[Exception], str | None]


class Target[T]:
    """A target whose search the tool's handler shares (`find`): the gate runs it, and the
    handler takes what it found (`of`)."""

    def __init__(self, find: Find[T], why: Why) -> None:
        self._find = find
        self._why = why

    async def calls(
        self, name: str, args: JsonObject, context: ToolContext
    ) -> list[CallAction] | str:
        try:
            found = await self._find(args, context)
        except Exception as error:
            if (words := self._why(error)) is None:
                raise
            return words
        action = tool_action(name)
        if found is None or action is None:
            return []
        if len(found.reaches) != 1:
            # A read spans them all; a call that acts in several acts in none: its handler asks.
            acts = action.effect != "reads"
            return [] if acts else [CallAction(r.connection.id, action) for r in found.reaches]
        connection_id = found.reach.connection.id
        kept = Targeted(self, args, connection_id, found.data)
        return [CallAction(connection_id, action, kept)]

    async def of(self, args: JsonObject, context: ToolContext) -> Found[T] | None:
        """For the handler: what the gate found for this call, its `Reach` made from `context`;
        for a call the gate bound to no account (a read, a card's run), the search run now,
        raising as it does."""
        kept = context.target
        if (
            kept is not None
            and kept.target is self
            and kept.arguments == args
            and kept.connection_id == context.action_connection_id
            and (reach := reach_bound(using(context), kept.connection_id)) is not None
        ):
            return Found([reach], cast(T, kept.found))
        return await self._find(args, context)


# The arguments a tool names its account by, in the order they are read.
_NAMED_BY = ("account", "workspace", "connection", "connection_id", "crm")


class NamedAccount:
    """The account a call's arguments name (`_NAMED_BY`, matched by id, address, name, workspace
    or CRM), among those doing its tool's kind of work (`needs`): every account named, or every
    candidate, for a read; for a call that acts, the one named, or the first when its handler
    takes the first (`first`), else none, and the handler asks which."""

    def __init__(self, first: Callable[[JsonObject], bool] | None = None) -> None:
        self._first = first

    async def calls(
        self, name: str, args: JsonObject, context: ToolContext
    ) -> list[CallAction] | str:
        needs = needs_of(name)
        action = tool_action(name)
        if not isinstance(needs, Account) or action is None:
            return []
        try:
            reaches = [
                r
                for r in reachable_from(context, needs.kind)
                if needs.provider is None or r.connection.provider == needs.provider
            ]
        except NotConnected:
            return []
        named = next((v for key in _NAMED_BY if isinstance(v := args.get(key), str) and v), None)
        chosen = [r for r in reaches if named is None or _named(r, named)]
        if action.effect != "reads":
            if len(chosen) > 1 and not (self._first is not None and self._first(args)):
                return []
            chosen = chosen[:1]
        return [CallAction(reach.connection.id, action) for reach in chosen]


# A tool with a row that declares no target names its account by its arguments.
NAMED_ACCOUNT = NamedAccount()
# One whose handler takes the first of several accounts the call could mean.
FIRST_UNLESS_NAMED = NamedAccount(lambda args: True)


class NoAccountYet:
    """A call whose account its handler chooses as it runs (a purchase, by the payment method it
    reads), and checks then (`permission_gate.payment_permission`): none before it runs."""

    async def calls(
        self, name: str, args: JsonObject, context: ToolContext
    ) -> list[CallAction] | str:
        return []


NO_ACCOUNT_YET = NoAccountYet()


def _named(reach: Reach, named: str) -> bool:
    wanted = named.strip().casefold()
    connection = reach.connection
    workspace = connection.workspace
    return wanted in {
        connection.id.casefold(),
        connection.address.casefold(),
        connection.name.casefold(),
        reach.account.casefold(),
        *(
            (
                workspace.id.casefold(),
                workspace.name.casefold(),
                workspace.address.casefold(),
                workspace.address.split(".")[0].casefold(),
            )
            if workspace
            else ()
        ),
        *((connection.crm.name.casefold(),) if connection.crm else ()),
    }
