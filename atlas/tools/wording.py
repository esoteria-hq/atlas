"""How a tool's result words a count: "1 page", "3 pages", "1,200 matches"."""


def counted(count: int, one: str, many: str | None = None) -> str:
    """`count` with `one` (the singular) or `many` (default: `one` with an s), in thousands."""
    return f"1 {one}" if count == 1 else f"{count:,} {many or one + 's'}"
