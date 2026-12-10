"""Cache-preserving anchored inline tool disclosure for deferred catalog tools.

Instead of mutating top-level `request.tools` mid-conversation (which invalidates OpenAI Responses
API and Anthropic Messages API prompt caches), disclosed tool definitions are rendered into a
deterministic developer note anchored immediately after the tool-result batch where each tool was
first disclosed. Earlier turns never move or change bytes, keeping the prompt-cache prefix intact.
"""

import json
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from typing import Literal, cast

from atlas.store.sessions import JsonObject, Message, StoredNote
from atlas.tool_names import current_name
from atlas.tools.registry import GET_DYNAMIC_TOOLS, namespace_of

DISCLOSURE_OPEN = "[DISCLOSED TOOLS]\n"

type DisclosureSource = Literal["skill", "discovery"]


@dataclass(frozen=True)
class ToolDisclosure:
    """One deferred catalog tool disclosed inline at a fixed history anchor."""

    name: str
    namespace: str
    description: str
    parameters: JsonObject
    insertion_point: int
    source: DisclosureSource


@dataclass(frozen=True)
class DisclosureAnchor:
    """All tools newly disclosed in one tool-result batch, anchored after its last tool message."""

    insertion_point: int
    disclosures: tuple[ToolDisclosure, ...]


def find_anchors(
    history: Sequence[Message],
    *,
    catalog: Sequence[JsonObject],
    eager_names: Collection[str],
) -> list[DisclosureAnchor]:
    """Scan settled `history` in contiguous tool-result batches and return each batch's newly
    disclosed catalog tools, anchored at the last `role == 'tool'` index of that batch.

    Strictly left-to-right and pure: appending later turns never alters any earlier anchor.
    """
    if not history or not catalog:
        return []
    by_name: dict[str, JsonObject] = {
        current_name(str(tool["name"])): tool
        for tool in catalog
        if isinstance(tool.get("name"), str)
    }
    disclosed: set[str] = {current_name(name) for name in eager_names}
    anchors: list[DisclosureAnchor] = []
    index = 0
    total = len(history)
    while index < total:
        if history[index].role != "tool":
            index += 1
            continue
        batch_start = index
        while index + 1 < total and history[index + 1].role == "tool":
            index += 1
        batch_end = index
        batch_items: list[ToolDisclosure] = []
        for pos in range(batch_start, batch_end + 1):
            for name, source in _triggered_by(history[pos]):
                canonical = current_name(name)
                if canonical in disclosed:
                    continue
                schema = by_name.get(canonical)
                if schema is None:
                    continue
                disclosed.add(canonical)
                batch_items.append(
                    ToolDisclosure(
                        name=canonical,
                        namespace=namespace_of(canonical) or "atlas",
                        description=str(schema.get("description") or ""),
                        parameters=cast(JsonObject, schema.get("parameters") or {}),
                        insertion_point=batch_end,
                        source=source,
                    )
                )
        if batch_items:
            anchors.append(DisclosureAnchor(batch_end, tuple(batch_items)))
        index = batch_end + 1
    return anchors


def _format_disclosure(disclosures: Sequence[ToolDisclosure]) -> str:
    """Render disclosed tool schemas into a deterministic developer-note block."""
    lines = [
        DISCLOSURE_OPEN.rstrip("\n"),
        (
            "The following permitted tools are now disclosed for this session. Invoke them"
            " directly by concrete tool name with arguments matching `parameters` (no"
            " GetDynamicTools round-trip needed), or via CallDynamicTool:"
        ),
    ]
    for item in disclosures:
        entry: JsonObject = {
            "name": item.name,
            "namespace": item.namespace,
            "description": item.description,
            "parameters": item.parameters,
        }
        lines.append(json.dumps(entry, ensure_ascii=False, sort_keys=True))
    return "\n".join(lines)


def apply_disclosures(
    history: Sequence[Message],
    *,
    catalog: Sequence[JsonObject],
    eager_names: Collection[str],
) -> list[Message]:
    """Return `history` with each newly disclosed tool batch anchored as a trusted note on the
    last tool-result message of that batch, leaving earlier messages and stored state untouched."""
    anchors = find_anchors(history, catalog=catalog, eager_names=eager_names)
    if not anchors:
        return list(history)
    projected = list(history)
    for anchor in anchors:
        message = projected[anchor.insertion_point]
        note = StoredNote(trusted=_format_disclosure(anchor.disclosures))
        projected[anchor.insertion_point] = replace(message, notes=(*message.notes, note))
    return projected


def _triggered_by(message: Message) -> list[tuple[str, DisclosureSource]]:
    if message.role != "tool" or message.display_metadata.ok is False:
        return []
    tool = current_name(message.tool_name or "")
    if tool not in ("Skill", GET_DYNAMIC_TOOLS):
        return []
    try:
        parsed: object = json.loads(message.content)
    except (ValueError, TypeError):
        return []
    if not isinstance(parsed, dict):
        return []
    payload = cast(JsonObject, parsed)
    if payload.get("error"):
        return []
    if tool == "Skill":
        raw = payload.get("disclosed_tools")
        if not isinstance(raw, list):
            return []
        return [
            (name, "skill") for name in cast(list[object], raw) if isinstance(name, str) and name
        ]
    # GetDynamicTools: disclose only when full schemas (`parameters`) were returned.
    if isinstance(payload.get("name"), str) and isinstance(payload.get("parameters"), dict):
        return [(cast(str, payload["name"]), "discovery")]
    listed = payload.get("tools")
    if isinstance(listed, list):
        found: list[tuple[str, DisclosureSource]] = []
        for entry in cast(list[object], listed):
            if not isinstance(entry, dict):
                continue
            item = cast(JsonObject, entry)
            if isinstance(item.get("name"), str) and isinstance(item.get("parameters"), dict):
                found.append((cast(str, item["name"]), "discovery"))
        return found
    return []
