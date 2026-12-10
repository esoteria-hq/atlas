"""Dispatch approved receipts through the original task guard and exact stored payload."""

from collections.abc import Callable
from dataclasses import replace

from atlas.approvals import approvals, checked_sends
from atlas.authority import AuthorityChanged, guarded
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.integrations.providers import Providers
from atlas.store.approvals import Card
from atlas.tools import action_review
from atlas.tools.cloud_computer_asks import computer_client
from atlas.tools.registry import ToolContext


async def execute(card: Card, context: ToolContext, guard: Callable[[], None]) -> Card:
    """Execute once under the caller's guard; callers own eligibility, approval and failures."""
    with guarded(guard):
        if card.kind == "tool.action":
            return await action_review.execute(
                card, replace(context, decision=replace(context.decision, authority_guard=guard))
            )
        if not isinstance(context.services.providers, Providers):
            raise AuthorityChanged("The connected providers are unavailable.")
        using = Using(
            context.database,
            context.services.providers,
            context.clock,
            stopped=context.run_state.stopped,
            waiting=context.run_state.waiting,
            cloud_computer=computer_client(context),
            before_request=guard,
            in_its_run=True,
        )
        devices = (
            context.services.devices
            if isinstance(context.services.devices, Devices)
            else Devices(context.database)
        )
        done = await approvals.execute(card, using, devices)
        return await checked_sends.found_at_once(done, using)
