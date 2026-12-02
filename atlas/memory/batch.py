"""`MemoryStore.apply_batch`'s operations, resolved against active and archived facts without
writing until every operation and the final layout have been accepted."""

from typing import Any, cast

from atlas.memory import archive, layout
from atlas.memory.layout import Line, Target
from atlas.memory.matching import find_unique_match, no_match_error

type Result = dict[str, Any]


def rewritten(target: Target, was: Line, content: str, section: str | None) -> Line | str:
    """The line a replace writes: in `section` when one is named, else in `was`'s own."""
    if section is not None and section.strip():
        return layout.place(target, content, section)
    return layout.with_words(was, content)


def apply_op(
    target: Target, working: list[Line], op: dict[str, object], label: str, superseded: set[str]
) -> tuple[tuple[str, list[str] | None] | None, str | None]:
    """Apply one op to `working`: `(None, line it replaced or removed)`, or `((error, closest
    lines), None)` when it fails. A replace records where its line stands as `op["_at"]`."""
    action, content, old_text = op.get("action"), content_of(op), text_of(op, "old_text")
    section = text_of(op, "section") or None
    if action == "add":
        if not content:
            return (f"{label}: content is required.", None), None
        line = layout.place(target, content, section)
        if isinstance(line, str):
            return (f"{label}: {line}", None), None
        if all(held.text != line.text for held in working):  # an add that exists is skipped
            working.append(line)
        return None, None
    if action not in ("replace", "remove"):
        return (f"{label}: unknown action. Use add, replace, or remove.", None), None
    if not old_text:
        return (f"{label}: old_text is required.", None), None
    if action == "replace" and not content:
        return (
            f"{label}: content is required — set this operation object's own 'content' to the "
            "COMPLETE new entry (or use action='remove' to delete).",
            None,
        ), None
    available = archive.candidates(target, working, superseded)
    texts = [line.text for line in available]
    index, ambiguous = find_unique_match(texts, old_text)
    if ambiguous:
        return (
            f"{label}: '{old_text}' matched multiple distinct entries -- be more specific.",
            None,
        ), None
    if index is None:
        miss = no_match_error(texts, old_text, str(action))
        return (f"{label}: {miss['error']}", miss.get("closest_entries")), None
    previous = available[index]
    superseded.add(previous.text)
    if action == "remove":
        if index < len(working):
            del working[index]
        return None, previous.text
    new = rewritten(target, previous, content, section)
    if isinstance(new, str):
        return (f"{label}: {new}", None), None
    if index >= len(working):
        index = len(working)
        working.append(new)
    else:
        working[index] = new
    working[:] = [line for i, line in enumerate(working) if line.text != new.text or i == index]
    op["_at"] = working.index(new)
    return None, previous.text


def extra(ops: list[dict[str, object]], previous: list[str | None]) -> Result:
    """The full text each replace or remove overwrote, keyed by 1-based op number, so a
    whole-entry write is never silent about what it lost."""
    replaced: dict[int, str] = {}
    removed: dict[int, str] = {}
    for number, (op, entry) in enumerate(zip(ops, previous, strict=True), 1):
        if entry is not None:
            (replaced if op.get("action") == "replace" else removed)[number] = entry
    extra: Result = {"replaced_entries": replaced} if replaced else {}
    if removed:
        extra["removed_entries"] = removed
    return extra


def operation(op: object) -> dict[str, object]:
    return dict(cast(dict[str, object], op)) if isinstance(op, dict) else {}


def text_of(op: dict[str, object], key: str) -> str:
    value = op.get(key)
    return value.strip() if isinstance(value, str) else ""


def content_of(op: dict[str, object]) -> str:
    """An op's content; `new_text` is its alias."""
    return text_of(op, "content") or text_of(op, "new_text")
