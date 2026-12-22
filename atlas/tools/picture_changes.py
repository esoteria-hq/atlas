"""What a change to a drawn picture moved, part by part: the picture the user has beside the one
just drawn, so a change to a T-shirt that also moved the face is caught by measuring, not by eye."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from atlas import pictures

# A cell of the parts' grid moved when this share of its pixels did.
_CELL_MOVED = 0.35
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

    def inner(self) -> list[int | None]:
        """The cells again, None for one that touches another part: it shows some of both, so a
        change to its neighbour would be blamed on it."""
        cells, wide = self.cells(), self.columns
        size = len(cells)

        def alone(at: int) -> bool:
            beside = [at - wide, at + wide]
            beside += [at - 1] * (at % wide > 0) + [at + 1] * (at % wide < wide - 1)
            return all(cells[near] == cells[at] for near in beside if 0 <= near < size)

        return [cell if alone(at) else None for at, cell in enumerate(cells)]


@dataclass(frozen=True)
class Moved:
    """How much of each part differs, in percent, away from its edges; parts that are the same are
    left out. `thin` names the parts with no inside, such as a kite's string, that differ: each of
    their cells shows what is behind them too."""

    percent: dict[str, int]
    thin: list[str]


def moved(before: bytes, after: str, parts: Parts) -> Moved:
    """What of the new picture (base64) differs from the user's. CPU-bound. Raises
    pictures.Unreadable."""
    shares = pictures.moved_by_cell(before, after, parts.columns, parts.rows)
    inner, every = parts.inner(), parts.cells()
    whole = Counter(inner)
    touched = Counter(
        part
        for part, share in zip(inner, shares, strict=False)
        if part is not None and share >= _CELL_MOVED
    )
    names = [ELSEWHERE, *parts.names]
    percent = {names[part]: round(100 * touched[part] / whole[part]) for part in sorted(touched)}
    edges = {part for part, share in zip(every, shares, strict=False) if share >= _CELL_MOVED}
    return Moved(
        percent={name: share for name, share in percent.items() if share},
        thin=[names[part] for part in sorted(edges) if part and not whole[part]],
    )
