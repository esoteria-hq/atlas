"""A file's lines as `Read` gives them, wherever the file is: numbered `N|text`, from the line
its `offset` names (from 1, or counting back from the end when negative, as Grok Bot's Read
takes it), within a size, saying where to read on."""

from atlas.tools.registry import JsonObject

# How many characters one read gives back at most, and how many lines it reads unless asked: a
# page and its JSON, mostly within the 40,000 bytes other results reach the model whole
# (`task_sources.SOURCE_BYTES`); live 2026-11-05..10 a 100,000-character page re-read saved
# results whole.
READ_CHARS = 32_000
READ_LINES = 2_000


def in_lines(text: str, longest: int = 4000) -> list[str]:
    """`text`'s lines, each longer than `longest` characters in pieces of that size."""
    return [
        line[start : start + longest]
        for line in text.splitlines()
        for start in range(0, max(len(line), 1), longest)
    ]


def offset_of(args: JsonObject) -> int:
    """The `offset` the model gave: a line from 1, or from the end when negative (-1 the last);
    1 when missing, 0 or not a whole number."""
    value = args.get("offset")
    return value if isinstance(value, int) and not isinstance(value, bool) and value else 1


def first_line(offset: int, total: int) -> int:
    """The line `offset` names in a file of `total` lines, from 1."""
    return offset if offset > 0 else max(1, total + offset + 1)


def numbered(
    path: str,
    first: int,
    lines: list[str] | tuple[str, ...],
    total: int,
    *,
    chars: int | None = READ_CHARS,
) -> JsonObject:
    """`lines` of a file of `total` lines, from line `first` (from 1), as `N|text` within `chars`
    (None: all of them): the read's result, saying where to read on."""
    if first > total:
        return {"error": f"offset {first} is past the end: {path} has {total:,} lines."}
    shown: list[str] = []
    used = 0
    for number, line in enumerate(lines, start=first):
        numbered_line = f"{number}|{line}"
        if shown and chars is not None and used + len(numbered_line) + 1 > chars:
            break
        shown.append(numbered_line)
        used += len(numbered_line) + 1
    last = first + len(shown) - 1
    result: JsonObject = {"path": path, "content": "\n".join(shown), "total_lines": total}
    if last < total:
        result["next_offset"] = last + 1
    result["message"] = f"Read lines {first:,}–{last:,} of {total:,} in {path}."
    return result
