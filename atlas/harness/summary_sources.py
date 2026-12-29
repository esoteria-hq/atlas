"""Coverage-aware historical samples, prefix projection, and redacted source anchors."""

import re
from collections.abc import Sequence

from atlas.harness.compression_text import addressed_for_prefix
from atlas.harness.messages import well_formed
from atlas.harness.tool_disclosure import apply_disclosures
from atlas.store.sessions import JsonObject, Message, StoredMessage
from atlas.text_security import redact
from atlas.tools.registry import SEND_TO_USER


def prefix_messages(
    raw_stored: Sequence[StoredMessage],
    *,
    tools: Sequence[JsonObject],
    catalog: Sequence[JsonObject],
) -> list[Message]:
    """Project `raw_stored` to match the live run's cached prefix bytes (addressed user turns and
    tool-disclosure placeholders)."""
    speaks = any(tool.get("name") == SEND_TO_USER for tool in tools)
    projected = well_formed(
        [addressed_for_prefix(stored) if speaks else stored.message for stored in raw_stored]
    )
    if catalog:
        return apply_disclosures(
            projected,
            catalog=catalog,
            eager_names={str(tool["name"]) for tool in tools if isinstance(tool.get("name"), str)},
        )
    return projected


_OMITTED_BANNER = "[Some records omitted; original message IDs remain searchable]\n"


def sample(records: Sequence[str], budget: int) -> str:
    if not records or budget <= 0:
        return ""
    if sum(len(record) + 2 for record in records) <= budget:
        return "\n\n".join(records)
    allowance = max(1, (budget - 2 * len(records)) // len(records))
    if allowance >= 200:
        return "\n\n".join(_pieces(record, allowance) for record in records)
    remaining = budget - len(_OMITTED_BANNER)
    target = max(1, remaining // 202)
    if len(records) <= target or remaining <= 0:
        return "\n\n".join(_pieces(record, allowance) for record in records)
    return _OMITTED_BANNER + _render_records(_select(records, target), remaining)


def _select(records: Sequence[str], target: int) -> list[str]:
    if target <= 1:
        return [records[-1]]
    indices = [i * (len(records) - 1) // (target - 1) for i in range(target)]
    return [records[index] for index in indices]


def _render_records(records: Sequence[str], budget: int) -> str:
    if sum(len(record) + 2 for record in records) <= budget:
        return "\n\n".join(records)
    allowance = max(1, (budget - 2 * len(records)) // len(records))
    return "\n\n".join(_pieces(record, allowance) for record in records)


def _pieces(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    marker = "\n[Sections omitted; recover original source with ReadTranscript]\n"
    if limit < 3 * len(marker) + 4:
        return text[: max(0, limit)]
    room = limit - 3 * len(marker)
    width = room // 4
    positions = (0, len(text) // 3, len(text) * 2 // 3, max(0, len(text) - width))
    return marker.join(text[position : position + width] for position in positions)


def anchors(messages: Sequence[StoredMessage]) -> str:
    exact: list[str] = []
    remaining = 8_000
    per_message = min(2_000, max(200, remaining // max(1, len(messages))))
    for stored in messages:
        used = 0
        for line in redact(stored.message.content).splitlines():
            if not re.search(
                r"https?://|saved/|\b\d{4}-\d{2}-\d{2}\b|\b(?:receipt|contract|artifact)[-_ ]",
                line,
                re.I,
            ):
                continue
            anchor = f"message_id={stored.id}: {line[:1000]}"
            if len(anchor) <= remaining and used + len(anchor) <= per_message:
                exact.append(anchor)
                used += len(anchor)
                remaining -= len(anchor)
    return "\n".join(exact)
