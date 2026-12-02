"""Dispatch approved receipts through the original task guard and exact stored payload."""

from collections.abc import Callable
from dataclasses import replace

from atlas.approvals import approvals, checked_sends
from atlas.authority import AuthorityChanged, guarded
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.providers import Providers
from atlas.store.approvals import Card
from atlas.tools import action_review
from atlas.tools.registry import ToolContext


async def execute(card: Card, context: ToolContext, guard: Callable[[], None]) -> Card:
    """Execute once under the caller's guard; callers own eligibility, approval and failures."""
    with guarded(guard):
        if card.kind == "tool.action":
            return await action_review.execute(card, replace(context, authority_guard=guard))
        if not isinstance(context.providers, Providers):
            raise AuthorityChanged("The connected providers are unavailable.")
        using = Using(
            context.database,
            context.providers,
            context.clock,
            stopped=context.stopped,
            waiting=context.waiting,
            cloud_computer=context.cloud_computer
            if isinstance(context.cloud_computer, CloudComputer)
            else None,
            before_request=guard,
        )
        devices = (
            context.devices if isinstance(context.devices, Devices) else Devices(context.database)
        )
        done = await approvals.execute(card, using, devices)
        # Carried out at once, the step waits on what Atlas can tell of a checked send's answer.
        return await checked_sends.found_at_once(done, using)
