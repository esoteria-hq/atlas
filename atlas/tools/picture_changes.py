"""What a change to a drawn picture moved, part by part: the picture the user has beside the one
just drawn, so a change to a T-shirt that also moved the face is caught by measuring, not by eye."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from atlas import pictures

# A cell of the parts' grid moved when this share of its pixels did.
_CELL_MOVED = 0.2
ELSEWHERE = "the rest"


@dataclass(frozen=True)
class Parts:
    """A picture's named parts on their grid (`contracts.drawn_pictures.PictureParts`)."""

    names: Sequence[str]
    columns: int
    rows: int
    runs: Sequence[int]

    def cells(self) -> list[int]:
        """Each cell's part, row by row: its place in `names` counted from one, or 0."""
        pairs = zip(self.runs[::2], self.runs[1::2], strict=False)
        return [part for part, count in pairs for _ in range(count)]


def moved(before: bytes, after: str, parts: Parts) -> dict[str, int]:
    """How much of each part of the new picture (base64) differs from the user's, in percent; parts
    that are the same are left out. CPU-bound. Raises pictures.Unreadable."""
    shares = pictures.moved_by_cell(before, after, parts.columns, parts.rows)
    cells = parts.cells()
    whole = Counter(cells)
    touched = Counter(
        part for part, share in zip(cells, shares, strict=False) if share >= _CELL_MOVED
    )
    names = [ELSEWHERE, *parts.names]
    percent = {names[part]: round(100 * touched[part] / whole[part]) for part in sorted(touched)}
    return {name: share for name, share in percent.items() if share}
