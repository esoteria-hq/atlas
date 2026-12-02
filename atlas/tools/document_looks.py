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
# A workbook's pages are its print render: Atlas's question about its controls would fail every
# page, though the workbook's own checks prove them.
_WORKBOOK = _Look(
    "This is a printed page of a workbook. Filters, frozen panes, hyperlinks and on-screen "
    "column widths don't show in print: never fail a page for those. ",
    "Check spreadsheet text for unreadable content, clipping, overlap and misaligned data. "
    "Tall rows for wrapped text and print pagination alone are not layout defects.",
)
# A slide is checked for the defects Grok Bot's slides executor checks each slide for: "text that
# overflows its box or is cut off", "low contrast between the text and the background", "empty
# space, or a crowded slide", "small text that a room cannot read", "template text that is left"
# (~/code/atlas-studies/grokbot/skills/managed/slides-executor/SKILL.md:295-300). Its emptiness is
# no defect: asked to fail a slide "left mostly empty", the look failed every title slide and every
# slide of three bullets (run 2026-11-09-13-32-04-8373), as a printed page's blank space below its
# text once failed every short document. Its template fit and fallback fonts (:299, :301) aren't
# asked: one slide's picture shows neither. Text running over the title is named, since recap
# slide 4 on Comparison ran three lines over its title and passed; and the look sees one slide,
# so a question about the whole deck failed every slide as "only this one slide is visible". A
# table's empty header row, a blank coloured band over a slide's figures, passed it unnamed. A
# slot left for the user's photo, as they asked, was failed as template text (PR #262's third run);
# a slide's own picture fills its slot, cropped to it, as the deck's writer puts it there.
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
# A storyboard's slides say what goes in each placeholder: the user approves that plan, which
# the slide question's "template text" failed, leaving the approved deck "Unfinished".
_STORYBOARD = _Look(
    _SLIDE.frame
    + "It is a storyboard slide: its text says what goes in each placeholder, a plan the user "
    "approves before the deck is written, so never fail it for that plan text. ",
    "Fail it only for text that overflows its placeholder or is cut off, or text overlapping "
    "other text or running over the title.",
    every_page=True,
)
_LOOKS: dict[str, _Look] = {".xlsx": _WORKBOOK, ".xls": _WORKBOOK, ".pptx": _SLIDE}
# Words in square brackets a draft or template leaves for what is still to be written
# ([quantities], [Customer name], [TBD]): one with a letter in it, so a numbered citation ([1],
# [12], [3, 4]) is none. PR #276's last slide kept "[quantities]" and its look passed it, though
# an earlier look in the same run had failed that slide for it.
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
    document's printed page; a deck's `storyboard` as one), asking `question` or that kind's
    own. A failed page fails the layout check and is named with what was seen on it: every one
    of a deck's, a document's first. A look that can't run leaves the check unavailable, unless
    a page already failed it. A deck's slide text holding placeholder words in square brackets
    fails its content check, each slide named, whatever the look says; never a storyboard's,
    whose plan lines may name what goes there that way."""
    if not storyboard:
        _placeholder_text(result)
    if not result.images:
        return
    if not context.look_at:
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
            answer = await context.look_at(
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
        except (LookFailed, ValueError, TypeError) as error:
            result.verification.layout = "failed" if failed else "unavailable"
            result.verification.warnings.append("Visual inspection unavailable: " + str(error))
            return
    result.verification.layout = "failed" if failed else "passed"


def _placeholder_text(result: Generated) -> None:
    """Fail the content check of a deck whose slides still hold placeholder words in square
    brackets (`_PLACEHOLDER`), naming each slide and its placeholders."""
    for number, text in enumerate(result.slide_text, 1):
        left = list(dict.fromkeys(_PLACEHOLDER.findall(text)))
        if left:
            result.verification.content = "failed"
            result.verification.warnings.append(
                f"Slide {number}: placeholder text left: {', '.join(left)}"
            )


# Page numbers as a question lists them: "3", "2-3", "2 to 4", "2, 3 and 5".
_NUMBERS = r"(\d+(?:\s*(?:-|–|to|and|,|&)\s*\d+)*)"


def _named(word: str, question: str, pages: int) -> frozenset[int]:
    """The pages (slides, for `word` slide) the caller's `question` names by number, such as
    "slide 3", "slides 2-3" or "slides 2 and 5": the look asks it of those alone. Told to pass a
    slide it wasn't about, the look still failed slide 1 of a question about slide 3 (PR #262's
    third round). Empty when it names none, or none the file has."""
    named: set[int] = set()
    for listed in re.finditer(rf"\b{word}s?\s+{_NUMBERS}", question, re.IGNORECASE):
        for start, end in re.findall(r"(\d+)(?:\s*(?:-|–|to)\s*(\d+))?", listed[1]):
            named.update(range(int(start), int(end or start) + 1))
    return frozenset(page for page in named if 1 <= page <= pages)


def _asked_of(word: str, page: int, pages: int, question: str) -> str:
    """The caller's `question` as page `page` of `pages` is asked it, `word` naming a page (slide
    or page): a question about slide 2 failed slides 1 and 3, which it wasn't about (PR #262's
    third run)."""
    return (
        f"This is {word} {page} of {pages}. If the question is about other {word}s than this one,"
        " pass it. " + question
    )


def checks_said(checks: Verification | None) -> str:
    """What a result tells the model of a file's checks. A finished file whose pages were drawn
    and looked at says so, so Atlas doesn't draw and look at them again with CheckDocument
    (.scratch/verification-2026-11-03/issues/49-document-check-twice.md). One whose checks failed
    or couldn't run is not finished: what went wrong, and what to do. Empty for a kind with no
    pages to look at or no checks."""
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
