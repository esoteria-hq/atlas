"""Pause a campaign's exact owned provider queue from a tool, as the Task Stop button does."""

from dataclasses import replace

from atlas.connections import campaign_controls
from atlas.tools.connected import using
from atlas.tools.registry import JsonObject, ToolContext


async def pause(campaign_id: str, context: ToolContext) -> JsonObject | None:
    """None when the campaign has no owned provider queue. Pausing only reduces work, so neither
    the run's own fence nor the tools it was offered keep a routine or subagent from it."""
    return await campaign_controls.pause(campaign_id, replace(using(context), before_request=None))
