"""How a judge looks at two pictures: whole, then each quarter close up at the same scale, writing
down what it sees of one quality after another before it says which one people would pick.

The looks are judged with the request left out, twice, once in each order, and averaged, so neither
the wording nor the place a picture was shown in decides.
"""

import json
import re
import tempfile
from pathlib import Path
from typing import Any

from claude_cli import ask
from PIL import Image
from qualities import BRIEF, LOOKS, Quality, written

type Json = dict[str, Any]

# Both pictures are brought to one size first: a bigger file isn't a better picture.
_WHOLE = 1536
_SEEN = 1024

_ANSWER = """\
For every quality write what you see in A and in B (a few words each, naming a place in the \
picture), then a number for each from 0 to 10, or null for both where it can't apply. Use the \
whole scale. When one picture is plainly ahead on a quality, the numbers are plainly apart: two \
pictures that differ at a glance must not end up level. Judge each quality on its own, whatever \
you thought of the last one."""

_LOOKS = f"""\
You look at pictures the way a crowd of ordinary people does, and can say why, as a professional \
art director can. You see two pictures, A and B: each whole, then its four quarters close up.
{_ANSWER}
{written(LOOKS)}
Then say how many of 100 ordinary people, shown both with nothing else, would like A more. Go by \
what they would feel in the first two seconds, not by cleverness or tidiness.
Answer with JSON only: {{"<quality>": {{"a": "...", "b": "...", "scores": [A, B]}}, ..., \
"of_100": <people for A>, "why": "under 25 words"}}"""

_BRIEF = f"""\
Two people were each asked for the same picture. You are the one who asked. You see A and B: each \
whole, then its four quarters close up. The looks are judged elsewhere; judge only these:
{_ANSWER}
{written(BRIEF)}
Answer with JSON only: {{"<quality>": {{"a": "...", "b": "...", "scores": [A, B]}}, ...}}"""


def _views(picture: Path, folder: Path) -> list[str | Path]:
    """The whole picture and its quarters, as files."""
    image = Image.open(picture).convert("RGB")
    scale = _WHOLE / max(image.size)
    size = (round(image.width * scale), round(image.height * scale))
    image = image.resize(size, Image.Resampling.LANCZOS)
    middle, half = image.width // 2, image.height // 2
    boxes = {
        "whole": (0, 0, image.width, image.height),
        "top left": (0, 0, middle, half),
        "top right": (middle, 0, image.width, half),
        "bottom left": (0, half, middle, image.height),
        "bottom right": (middle, half, image.width, image.height),
    }
    parts: list[str | Path] = []
    for name, box in boxes.items():
        file = folder / f"{picture.parent.parent.name}-{len(parts)}-{abs(hash(picture))}.png"
        image.crop(box).save(file)
        parts += [f"{name}:", file]
    return parts


def _asked(model: str, system: str, words: str, a: Path, b: Path, need: dict[str, Quality]) -> Json:
    with tempfile.TemporaryDirectory() as made:
        folder = Path(made)
        parts = [words, "Picture A.", *_views(a, folder), "Picture B.", *_views(b, folder)]
        said = ""
        for _ in range(3):
            said = ask(model, system, parts, side=_SEEN)
            found = re.search(r"\{.*\}", said, re.S)
            try:
                answer: Json = json.loads(found.group()) if found else {}
            except json.JSONDecodeError:
                continue
            if all(name in answer for name in need):
                return answer
    raise ValueError(f"no scores in {said[:200]!r}")


def looks(model: str, first: Path, second: Path) -> Json:
    """Each quality of the looks for both, and the share of people for the first."""
    return _both(model, _LOOKS, "Which is better, quality by quality?", first, second, LOOKS)


def brief(model: str, request: str, first: Path, second: Path) -> Json:
    """How well each answers the request."""
    return _both(model, _BRIEF, f"The request: {request}", first, second, BRIEF)


def _both(
    model: str, system: str, words: str, first: Path, second: Path, need: dict[str, Quality]
) -> Json:
    """Both orders, averaged. `spread` is how far the two orders were apart, to see its noise."""
    one = _asked(model, system, words, first, second, need)
    other = _asked(model, system, words, second, first, need)
    scores: dict[str, list[float] | None] = {}
    for name in need:
        there, back = one[name]["scores"], other[name]["scores"]
        # A quality that can't apply comes back as null, or as null for each picture.
        if not there or not back or None in there or None in back:
            scores[name] = None
            continue
        scores[name] = [(there[0] + back[1]) / 2, (there[1] + back[0]) / 2]
    found: Json = {"scores": scores, "said": [one, other]}
    if "of_100" in one and "of_100" in other:
        found["share"] = (one["of_100"] + 100 - other["of_100"]) / 200
        found["spread"] = abs(one["of_100"] - (100 - other["of_100"])) / 100
    return found
