"""Memory changed since a session was last told it (its frozen prompt, or the newest Task note
it holds), for the Task note beside its unchanged cached prefix, and what the user had Atlas
forget that the memory the session was shown still holds, or loses (`without_forgotten`)."""

import re
from collections.abc import Callable, Sequence
from datetime import datetime

from atlas.memory.store import (
    BLOCK_HEADERS,
    CHAR_LIMITS,
    PROMPT_ORDER,
    MemorySnapshot,
    memory_snapshot,
)

_LEFT_OUT = "[Only the first part of this store is shown; the rest was left out.]"
# A forgotten line the session was shown, in its frozen prompt or a note: the chat is told once
# the user forgot it (docs/adr/2026-10-31-forget-purges-everywhere-and-keeps-a-marker.md).
_FORGOTTEN = (
    "[Forgotten: the user had Atlas forget what you knew about “{topic}” after this chat began."
    " Your instructions may still hold it: don't use it, bring it up or save it again.]"
)

# How a Task note's copy of the changed memory begins; Forget everything drops every note holding
# one (`Agent.rebuild_prompts`).
MEMORY_CHANGED = "[Memory changed since this chat began."
# A store's block as a prompt or a note holds it (`store._render_block`): from its header line to
# the blank line, or the end of <memory_context>, after it.
_HEADERS = "|".join(map(re.escape, BLOCK_HEADERS.values()))
_BLOCK = re.compile(
    rf"^(?:{_HEADERS}) \[.*?(?=\n\n|\n</memory_context>|\Z)", re.MULTILINE | re.DOTALL
)


# A memory line as a block shows it (`layout.render`, evidence in words): after its bullet, a
# card field's label, the line's words, then when and where it was learned.
_SHOWN_LINE = re.compile(
    r"^\s*-\s+(?:\*\*(?P<label>[^*]+?):\*\*\s*)?(?P<words>.*?)"
    r"(?:\s\((?:you said|heard|inferred from what you said)\b.*, [A-Z][a-z]{2} \d{1,2}, \d{4}\))?$"
)


def line_words(line: str) -> str:
    """A memory line as a block shows it, as its words alone: no bullet, a card field's label
    without its marks ("Name: Dana"), and not when or where it was learned. A line of another
    shape comes back as it is."""
    shown = _SHOWN_LINE.match(line)
    if shown is None or not shown["words"]:
        return line.strip()
    return f"{shown['label']}: {shown['words']}" if shown["label"] else shown["words"]


def holds_memory(frozen_prompt: str) -> bool:
    """Whether a frozen prompt has a place for memory: its <memory_context>, or a store's block."""
    return "<memory_context>" in frozen_prompt or any(
        header in frozen_prompt for header in BLOCK_HEADERS.values()
    )


def shown_memory(frozen_prompt: str, told: Sequence[str] = ()) -> str:
    """The memory lines a session was shown: those of the stores' blocks in its frozen prompt and
    of the copies its earlier Task notes carried (`told`), never the instructions around them."""
    return "\n".join(
        line
        for text in (frozen_prompt, *told)
        for block in _BLOCK.findall(text)
        for line in block.splitlines()
        if line.lstrip().startswith("- ")
    )


def without_forgotten(text: str, forgotten: Callable[[str], bool]) -> str:
    """`text` (a frozen prompt, or a Task note's reference context) with each memory line
    `forgotten` says is forgotten taken out of the stores' blocks it holds, a card field keeping
    its label; every other character as it was."""

    def kept(block: re.Match[str]) -> str:
        lines = (_unless_forgotten(line, forgotten) for line in block[0].split("\n"))
        return "\n".join(line for line in lines if line is not None)

    return _BLOCK.sub(kept, text)


def _unless_forgotten(line: str, forgotten: Callable[[str], bool]) -> str | None:
    shown = _SHOWN_LINE.match(line)
    if shown is None or not shown["words"]:
        return line
    words, label = shown["words"], shown["label"]
    if not (forgotten(words) or (label and forgotten(f"{label}: {words}"))):
        return line
    return line[: shown.start("words")].rstrip() if label else None


def current_memory_context(
    frozen_prompt: str,
    *,
    as_of: datetime,
    snapshot: MemorySnapshot | None = None,
    forgotten: Sequence[str] = (),
    told: Sequence[str] = (),
) -> str:
    """Each store that isn't as the session was last told it (the user's profile first), as it is
    now, read `as_of`: last told by the newest of its earlier Task notes that named the store
    (`told`, their reference contexts, oldest first), else by the frozen prompt, so a change is
    told once and a store put back as the chat began is told too; a store emptied since says
    EMPTY; then, for each topic the user had Atlas forget that the session was shown (`forgotten`,
    the markers' labels) and no note has named yet, not to use it. "" when nothing is news. A
    Task note carries it when it is written."""
    latest = snapshot or memory_snapshot()
    blocks: list[str] = []
    for target in PROMPT_ORDER:
        header = BLOCK_HEADERS[target]
        shown = next((note for note in reversed(told) if header in note), frozen_prompt)
        emptied = f"{header}: EMPTY (all entries forgotten)."
        limit = CHAR_LIMITS[target] * 2 + 1_000
        block = latest.blocks[target]
        block = block[:limit] + "\n" + _LEFT_OUT if len(block) > limit else block
        as_told = block in shown if block else header not in shown or emptied in shown
        if as_told:
            continue
        blocks.append(block or emptied)
    notices = [_FORGOTTEN.format(topic=topic) for topic in forgotten]
    blocks += [notice for notice in notices if not any(notice in note for note in told)]
    if not blocks:
        return ""
    heading = (
        f"{MEMORY_CHANGED} These are the stores as of "
        f"{as_of:%A, %B %d, %Y, %H:%M %Z}; they replace the copies in your instructions, "
        "including any marked EMPTY.]"
    )
    return "\n\n".join([heading, *blocks])
