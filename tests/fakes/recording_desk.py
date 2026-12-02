"""A recording desk for decision tests: the second adapter of the `CardDesk` port
(`atlas/tools/tool_context.py`), beside the API's (`atlas.api.proposed_cards.DeskCards`). It
applies the action decision as the API's does (`actions.apply_proposed`), keeps what that asked
of it, answers a typed "send it" with a fixed result and gives every settled result back
unchanged, with no approval desk, socket or Rolodex followers."""

import json
from dataclasses import dataclass, field

from atlas.tools.actions import apply_proposed
from atlas.tools.proposed_cards import Proposal
from atlas.tools.registry import ToolContext

# What the desk answers a typed "send it" with.
SENDING = json.dumps({"status": "sending", "message": "Sending on the user's word."})


@dataclass
class RecordingDesk:
    """The drafts decided as the user's typed yes (`typed`), and each settled step's result with
    whether its card was left waiting (`settled_steps`)."""

    typed: list[str] = field(default_factory=list[str])
    settled_steps: list[tuple[str, bool]] = field(default_factory=list[tuple[str, bool]])

    async def apply(self, proposal: Proposal, output: str, context: ToolContext) -> str:
        return await apply_proposed(proposal, output, context, self)

    def typed_yes(self, card_id: str) -> str:
        self.typed.append(card_id)
        return SENDING

    def settled(self, output: str, context: ToolContext, *, waiting: bool) -> str:
        self.settled_steps.append((output, waiting))
        return output
