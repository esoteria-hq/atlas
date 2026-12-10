"""How a made file's rendered pages are looked at before Atlas calls it finished, each as the
kind of page it is (a document's printed page, a workbook's print render, a deck's slide), and
what a result tells the model of the checks and of a deck's layouts."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from atlas.document_models import Generated, Verification
from atlas.pictures import Picture
from atlas.tools.registry import JsonObject, LookFailed, ToolContext
from atlas.tools.tool_context import LookUnavailable


@dataclass(frozen=True)
class _Look:
    """How a rendered page of one kind of file is looked at: words before the question that say
    what such a page is, the question asked when the caller has none, and whether every page is
    looked at (a deck's fix pass needs each failing slide named) or the first failed page ends
    the look."""

    frame: str
    question: str
    every_page: bool = False


_PAGE = _Look(
    "This is one printed page of a document. Blank space below the text, as on a last page or a "
    "short page, is how pages are: never fail a page for it. ",
    "Check readability, clipping, overlap and table layout.",
)
_WORKBOOK = _Look(
    "This is a printed page of a workbook. Filters, frozen panes, hyperlinks and on-screen "
    "column widths don't show in print: never fail a page for those. ",
    "Check spreadsheet text for unreadable content, clipping, overlap and misaligned data. "
    "Tall rows for wrapped text and print pagination alone are not layout defects.",
)
_SLIDE = _Look(
    "This is one slide of a deck, and you see only this slide: judge what it shows, and never "
    "fail it because the deck's other slides aren't visible. Text that runs over the title or "
    "over other text always fails it. A title, section or closing slide is sparse, and a few "
    "lines leave space around them: never fail a slide for the space around its text. Space "
    "or an empty frame left for a picture, or a line naming the picture to put there (Product "
    "photo), is a slot kept for the user's picture: never fail a slide for it. A picture "
    "filling its frame is the slide's own picture, cropped to fit: never fail a slide for what "
    "it shows or how it is cropped. ",
    "Fail it for text that overflows its placeholder or is cut off, text overlapping other "
    "text or running over the title, low contrast between the text and the background, a "
    "crowded slide, text too small for a room to read, a table row or header band with no text, "
    "or template text left in (Click to add text, Lorem ipsum, Name Title or Position).",
    every_page=True,
)
_STORYBOARD = _Look(
    _SLIDE.frame
    + "It is a storyboard slide: its text says what goes in each placeholder, a plan the user "
    "approves before the deck is written, so never fail it for that plan text. ",
    "Fail it only for text that overflows its placeholder or is cut off, or text overlapping "
    "other text or running over the title.",
    every_page=True,
)
_LOOKS: dict[str, _Look] = {".xlsx": _WORKBOOK, ".xls": _WORKBOOK, ".pptx": _SLIDE}
_PLACEHOLDER = re.compile(r"\[(?=[^\[\]\n]*[^\W\d_])[^\[\]\n]{1,80}\]")


async def inspect_images(
    result: Generated,
    context: ToolContext,
    name: str,
    question: str = "",
    *,
    storyboard: bool = False,
) -> None:
    """Look at the rendered pages of the file `name` as the kind of page it is (`_LOOKS`, else a
    document's printed page; a deck's `storyboard` as one), asking `question` or that kind's own.
    With no model here to look at all, the file is as one with no look, saying why."""
    if not storyboard:
        _placeholder_text(result)
    if not result.images:
        return
    if not context.services.look_at:
        result.verification.warnings.append("Visual inspection is unavailable.")
        return
    look = _LOOKS.get(Path(name).suffix.lower(), _PAGE)
    page_word = "Slide" if look is _SLIDE else "Page"
    if storyboard and look is _SLIDE:
        look = _STORYBOARD
    failed = False
    named = _named(page_word.lower(), question, len(result.images))
    for page, image in enumerate(result.images, 1):
        if named and page not in named:
            continue
        try:
            answer = await context.services.look_at(
                Picture("image/jpeg", image),
                look.frame
                + (
                    _asked_of(page_word.lower(), page, len(result.images), question)
                    if question
                    else look.question
                )
                + ' Return only JSON: {"passed": true or false, "reason": "what you saw"}.',
            )
            verdict: Any = json.loads(answer)
            if not isinstance(verdict, dict):
                raise ValueError("Visual inspection returned no usable verdict.")
            verdict = cast(JsonObject, verdict)
            if verdict.get("passed") is not True:
                failed = True
                result.verification.warnings.append(
                    f"{page_word} {page}: " + str(verdict.get("reason", "Layout check failed."))
                )
                if not look.every_page:
                    break
        except LookUnavailable as error:
            result.verification.layout = "not_applicable"
            result.verification.warnings.append(f"Visual inspection is unavailable: {error}")
            return
        except (LookFailed, ValueError, TypeError) as error:
            result.verification.layout = "failed" if failed else "unavailable"
            result.verification.warnings.append("Visual inspection unavailable: " + str(error))
            return
    result.verification.layout = "failed" if failed else "passed"


def _placeholder_text(result: Generated) -> None:
    for number, text in enumerate(result.slide_text, 1):
        left = list(dict.fromkeys(_PLACEHOLDER.findall(text)))
        if left:
            result.verification.content = "failed"
            result.verification.warnings.append(
                f"Slide {number}: placeholder text left: {', '.join(left)}"
            )


_NUMBERS = r"(\d+(?:\s*(?:-|–|to|and|,|&)\s*\d+)*)"


def _named(word: str, question: str, pages: int) -> frozenset[int]:
    named: set[int] = set()
    for listed in re.finditer(rf"\b{word}s?\s+{_NUMBERS}", question, re.IGNORECASE):
        for start, end in re.findall(r"(\d+)(?:\s*(?:-|–|to)\s*(\d+))?", listed[1]):
            named.update(range(int(start), int(end or start) + 1))
    return frozenset(page for page in named if 1 <= page <= pages)


def _asked_of(word: str, page: int, pages: int, question: str) -> str:
    return (
        f"This is {word} {page} of {pages}. If the question is about other {word}s than this one,"
        " pass it. " + question
    )


def checks_said(checks: Verification | None) -> str:
    """What a result tells the model of a file's checks."""
    if checks is None:
        return ""
    if checks.outcome == "passed":
        if checks.layout != "passed" or not checks.pages:
            return ""
        pages = "its 1 page was" if checks.pages == 1 else f"its {checks.pages} pages were"
        return (
            f" Its checks passed: {pages} drawn and looked at, so this is its check and"
            " CheckDocument would only repeat it."
        )
    how = "failed" if checks.outcome == "failed" else "couldn't run"
    why = " ".join(checks.warnings) or "No reason was given."
    return (
        f" Not finished: its checks {how}. {why} Fix the file and publish it again. If you can't,"
        " tell the user what failed and offer this version as unfinished; never present it as"
        " done or put it in their drive."
    )


def layouts_said(result: Generated) -> JsonObject:
    """A deck's layouts, which its slides' `layout` names, as its result lists them: `picture`
    only on a layout that has a picture placeholder."""
    if not result.layouts:
        return {}
    return {"layouts": [layout.model_dump(exclude_defaults=True) for layout in result.layouts]}
