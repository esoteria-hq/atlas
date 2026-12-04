"""`FetchConnectedActivity`: a read of how the user already works, for its local sources,
the user's Claude Code and Codex on their Mac (the Coding tool setup). Asked in chat only, it holds
on its own card first, as Shell on the Mac does: the user's Allow there is the one permission, and
nothing is read before it. Then it asks the Mac with Files on (`coding_tools.read`), which sends at
most 40 names and shortened prompts, never a secret, link, path, email or the assistant's replies
(docs/adr/2026-11-12-atlas-reads-the-users-coding-tool-setup-after-its-card.md)."""

import json
from datetime import UTC, datetime
from typing import Any

from atlas import config
from atlas.devices.devices import Devices
from atlas.tools.action_cards import ActionCard, Call, Line
from atlas.tools.arguments import text
from atlas.tools.on_the_mac import ask_mac, on_mac
from atlas.tools.registry import (
    JsonObject,
    OnTheMac,
    Step,
    ToolContext,
    Words,
    register,
    tool_error,
)
from atlas.tools.untrusted import FROM_OTHERS

TOOL = "FetchConnectedActivity"
# The setup is files on the user's Mac, so Files' switch is the one it goes by.
CONNECTOR = "mac_files"
_WITHIN_S = 30
# Each source by the name the user knows it by.
SOURCES = {"claude_code": "Claude Code", "codex": "Codex"}
# What the card says each read gives Atlas.
_READS = {
    "claude_code": "Connector names, plugins, skill and command names, and your recent prompts,"
    " shortened. Never secrets, links, file paths, emails or Claude's replies.",
    "codex": "Connector names, skill and prompt names, and your recent prompts, shortened. Never"
    " secrets, links, file paths, emails or Codex's replies.",
}
_NO_PREPARER = "No action-review preparer is connected."


async def fetch_connected_activity(args: JsonObject, context: ToolContext) -> str:
    source = text(args, "source")
    if source not in SOURCES:
        return tool_error("source must be claude_code or codex.")
    devices = context.devices
    if not isinstance(devices, Devices):
        return tool_error("This Atlas can't reach the user's computers.")
    if context.reviewed_card_id is None:
        macs = [d.device_id for d in devices.switched_on(CONNECTOR) if d.platform == "macos"]
        if not macs:
            return tool_error(
                devices.unreachable(CONNECTOR)
                or "Files is switched on only for a computer that isn't a Mac."
            )
        named = text(args, "machineId")
        if context.prepare_review is None:
            return tool_error(_NO_PREPARER)
        # Its card is the ask: nothing is read before the user's Allow, on the Mac it names.
        held = {"source": source, "machineId": named if named in macs else macs[0]}
        return await context.prepare_review(TOOL, held, context)
    answered = await ask_mac(
        context,
        CONNECTOR,
        "coding_tools.read",
        {"source": source},
        within_s=_WITHIN_S,
        device_id=text(args, "machineId"),
        changes=False,
    )
    if isinstance(answered, str):
        return answered
    said = _said(source, answered.device_name, answered.result)
    return json.dumps({**on_mac(answered), **said}, ensure_ascii=False)


def _said(source: str, mac: str, found: JsonObject) -> JsonObject:
    """What the Mac found, for the model: each item's kind, title, excerpt and time, the tool's
    use, and a note saying why there is nothing."""
    label = SOURCES[source]
    items = [_item(each) for each in found["items"]]
    said: dict[str, Any] = {
        "source": source,
        "found": found["found"],
        "session_count": found["session_count"],
    }
    if (last := found["last_active_at_ms"]) is not None:
        said["last_active_at"] = _when(last)
    said["items"] = items
    if not found["found"]:
        said["note"] = f"{label} isn't set up on {mac}."
    elif not items:
        said["note"] = (
            f"{label} is set up on {mac}, with no connectors, plugins, skills, commands or recent"
            " prompts to show."
        )
    said["untrusted"] = FROM_OTHERS
    return said


def _item(found: JsonObject) -> JsonObject:
    item: JsonObject = {"kind": found["kind"], "title": found["title"]}
    if found.get("excerpt"):
        item["excerpt"] = found["excerpt"]
    if (at := found.get("occurred_at_ms")) is not None:
        item["time"] = _when(at)
    return item


def _when(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, config.rep_timezone() or UTC).isoformat(
        timespec="minutes"
    )


def _card(call: Call) -> ActionCard:
    source = str(call.arguments.get("source"))
    label = SOURCES.get(source, "coding tool")
    return ActionCard(
        label,
        f"Read your {label} setup",
        "Allow",
        (Line("Reads", "source", shown=lambda value: _READS.get(str(value))),),
        quiet=("machineId",),
        no="Deny",
    )


def _step(args: JsonObject) -> Words | None:
    label = SOURCES.get(str(args.get("source")))
    return ("read", f"your {label} setup") if label else None


_SCHEMA: JsonObject = {
    "description": (
        "Fetch a bounded summary of one of the user's connected sources so you can understand"
        " how they already work. Only call after the user explicitly asks you to use, or grants"
        " access in this conversation to, that source. Never call proactively. Returns up to 40"
        " items, each with a kind, a title, a short excerpt, and a time when known; never full"
        " threads or configuration values. An empty result carries a note saying why. Sources:"
        " claude_code: the Claude Code setup on the user's own computer, read by their desktop"
        " app after they approve a permission card: MCP connector names and transports,"
        " installed plugins, skill and command names, and the user's recent prompts, shortened."
        " Never secrets, URLs, file paths, emails, or the assistant's replies. codex: the Codex"
        " CLI setup on the user's own computer, read the same way: MCP connector names and"
        " transports, skill and prompt names, and the user's recent prompts, shortened. A local"
        " source shows the user one approval card before anything is read; your framing line is"
        " the ask, so do not put a confirmation widget in front of the call. If the user"
        " declines, or their desktop app is closed, the call fails with a reason; tell the user"
        " in a line and offer another way, such as pasting their instructions file. A local"
        " result also carries usage (session_count, last_active_at) and says found: false when"
        " that tool is not set up on the computer. Use what comes back to propose new routines"
        " and connectors, or to remake an old connector through AskToConnect with fresh"
        " credentials from the user. Never copy configuration or credentials. It is the only"
        " way into that setup: when the user asks how they use Claude Code or Codex, call it"
        " first, and never read ~/.claude, ~/.claude.json or ~/.codex yourself with Read,"
        " Shell or a command on their computer, nor look for another way in when one is refused."
        " Not for a project's own files or instructions on their computer: read those with Read"
        " and its"
        " machineId."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "source": {
                "type": "string",
                "enum": list(SOURCES),
                "description": "The connected source to read. Only sources currently connected"
                " for this user are available.",
            },
        },
        "required": ["source"],
    },
}

register(
    TOOL,
    _SCHEMA,
    fetch_connected_activity,
    needs=OnTheMac(CONNECTOR),
    card=_card,
    namespace="computer",
    step=Step(("read", "your coding tool setup"), about=_step),
)
