"""Whether a judge picks the pictures people pick: run it before trusting a new judge, model or
wording. The votes are Rapidata's open ones (CC BY 4.0): pairs made for one request, by image models
and by models writing SVG, each judged by about ten people. Only pairs they clearly agreed on count.

PYTHONPATH=. uv run --with pyarrow python evals/drawn-pictures/people.py collect 80
PYTHONPATH=. uv run python evals/drawn-pictures/people.py ask tune [--judge claude-opus-5-6]

Change the judge on the `tune` half as often as you like, then ask the `exam` half once.
"""

import argparse
import hashlib
import importlib
import io
import json
import math
import urllib.request
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any, override

import eyes
from PIL import Image
from suite import JUDGE, RUNS

type Json = dict[str, Any]

_PAIRS = RUNS / "people"
_SITE = "https://huggingface.co"
_VOTES = {
    "code": "Rapidata/text-to-svg-human-feedback-benchmark",
    "image": "Rapidata/text-to-image-human-feedback-benchmark",
}
# The share of votes one picture took, from which people are said to agree.
_AGREED = 0.72
_BLOCK = 1 << 20


def _get(url: str, first: int, last: int) -> tuple[bytes, str, int]:
    """Bytes `first` to `last` of a file, where it really is, and its size."""
    asked = urllib.request.Request(url, headers={"Range": f"bytes={first}-{last}"})
    with urllib.request.urlopen(asked, timeout=60) as answer:
        size = int(answer.headers["Content-Range"].split("/")[1])
        return answer.read(), answer.url, size


class _Remote(io.RawIOBase):
    """A file read from the network a block at a time, since one pair is wanted from each."""

    def __init__(self, url: str) -> None:
        _, self._url, self._size = _get(url, 0, 0)
        self._at = 0
        self._blocks: dict[int, bytes] = {}

    @override
    def readable(self) -> bool:
        return True

    @override
    def seekable(self) -> bool:
        return True

    @override
    def tell(self) -> int:
        return self._at

    @override
    def seek(self, offset: int, whence: int = 0) -> int:
        self._at = offset + {0: 0, 1: self._at, 2: self._size}[whence]
        return self._at

    @override
    def read(self, size: int = -1) -> bytes:
        left = self._size - self._at
        wanted, out = left if size < 0 else min(size, left), b""
        while len(out) < wanted:
            block, inside = divmod(self._at, _BLOCK)
            if block not in self._blocks:
                end = min(self._size, (block + 1) * _BLOCK) - 1
                self._blocks[block], _, _ = _get(self._url, block * _BLOCK, end)
            part = self._blocks[block][inside : inside + wanted - len(out)]
            out += part
            self._at += len(part)
        return out


def _on_white(data: bytes) -> Image.Image:
    """The picture as voters saw it: a see-through one on a white page."""
    image = Image.open(io.BytesIO(data)).convert("RGBA")
    page = Image.new("RGBA", image.size, "white")
    page.alpha_composite(image)
    return page.convert("RGB")


def _rows(url: str) -> Iterator[Json]:
    # Only `collect` needs it, so it isn't one of the repo's packages.
    parquet: Any = importlib.import_module("pyarrow.parquet")
    file = parquet.ParquetFile(_Remote(url), buffer_size=_BLOCK)
    votes = [f"weighted_results_image{side}_preference" for side in "12"]
    for batch in file.iter_batches(batch_size=2, columns=["prompt", "image1", "image2", *votes]):
        yield from batch.to_pylist()


def _collected(job: tuple[str, int, str]) -> bool:
    """One pair people agreed on, from one file of the votes."""
    kind, number, path = job
    folder = _PAIRS / f"{kind}-{number:03d}"
    if (folder / "votes.json").exists():
        return True
    url = f"{_SITE}/datasets/{_VOTES[kind]}/resolve/main/{path}"
    for _, row in zip(range(80), _rows(url), strict=False):
        one, other = (row[f"weighted_results_image{side}_preference"] for side in "12")
        if not one and not other:
            continue
        share = one / (one + other)
        if max(share, 1 - share) < _AGREED:
            continue
        folder.mkdir(parents=True, exist_ok=True)
        for side in "12":
            _on_white(row[f"image{side}"]["bytes"]).save(folder / f"{side}.png")
        votes = {"request": row["prompt"], "share": share}
        (folder / "votes.json").write_text(json.dumps(votes, indent=1, ensure_ascii=False))
        return True
    return False


def collect(each: int) -> None:
    """`each` pairs of either kind, spread over all the requests."""
    jobs: list[tuple[str, int, str]] = []
    for kind, name in _VOTES.items():
        with urllib.request.urlopen(f"{_SITE}/api/datasets/{name}/tree/main/data") as answer:
            files = sorted(one["path"] for one in json.loads(answer.read()))
        jobs += [(kind, n, files[n * len(files) // each]) for n in range(each)]
    with ThreadPoolExecutor(12) as pool:
        print(sum(pool.map(_collected, jobs)), "pairs in", _PAIRS)


def half(which: str) -> dict[str, Json]:
    """Half the pairs, dealt by request, so no exam request was ever tuned on."""
    found: dict[str, Json] = {}
    for file in sorted(_PAIRS.glob("*/votes.json")):
        votes = json.loads(file.read_text())
        exam = hashlib.sha256(votes["request"].encode()).digest()[-1] % 2
        if ("tune", "exam")[exam] == which:
            found[file.parent.name] = votes
    return found


def within(right: int, asked: int) -> str:
    """A share and where the true one lies, 19 times in 20 (Wilson)."""
    share, z = right / asked, 1.96
    middle = (share + z * z / (2 * asked)) / (1 + z * z / asked)
    spread = z * math.sqrt(share * (1 - share) / asked + z * z / (4 * asked * asked))
    spread /= 1 + z * z / asked
    return f"{share:.0%} of {asked} (between {middle - spread:.0%} and {middle + spread:.0%})"


def ask(which: str, judge: str, at_once: int) -> None:
    """How often the judge picks what people picked."""
    votes = half(which)

    def agrees(name: str) -> bool:
        kept = _PAIRS / name / f"{judge}.json"
        if not kept.exists():
            said = eyes.looks(judge, _PAIRS / name / "1.png", _PAIRS / name / "2.png")
            kept.write_text(json.dumps(said, indent=1, ensure_ascii=False))
        share: float = json.loads(kept.read_text())["share"]
        return (share > 0.5) == (votes[name]["share"] > 0.5)

    with ThreadPoolExecutor(at_once) as pool:
        right = dict(zip(votes, pool.map(agrees, votes), strict=True))
    for kind in ("code", "image", ""):
        mine = [same for name, same in right.items() if name.startswith(kind)]
        print(f"{kind or 'both':6} {within(sum(mine), len(mine))}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    todo = parser.add_subparsers(dest="todo", required=True)
    todo.add_parser("collect").add_argument("each", type=int)
    asking = todo.add_parser("ask")
    asking.add_argument("half", choices=("tune", "exam"))
    asking.add_argument("--judge", default=JUDGE)
    asking.add_argument("--at-once", type=int, default=10)
    asked = parser.parse_args()
    if asked.todo == "collect":
        collect(asked.each)
    else:
        ask(asked.half, asked.judge, asked.at_once)


if __name__ == "__main__":
    main()
