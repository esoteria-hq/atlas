"""A document's pages are looked at before Atlas calls it finished, each as the kind of page it is.
A workbook's pages are its print render, where filters, frozen panes, links and on-screen widths
don't show, so the look is told never to fail a page for those; Atlas's own question about them
would otherwise fail every page (seen 2026-10-20: "a print-layout warning remains" on a workbook
whose controls all held). A Word or PDF page is a printed page, where blank space below the text
(a last page, or a short one-page brief) is how pages are: failing it sent Atlas rewriting a
one-page document fourteen times (.scratch/verification-2026-11-03/issues/19-slow-document.md)."""

import asyncio
from types import SimpleNamespace
from typing import cast

from atlas.document_models import Generated, Verification
from atlas.pictures import Picture
from atlas.tools.document_looks import inspect_images
from atlas.tools.registry import LookFailed, ToolContext


def looked(question: str, name: str) -> list[str]:
    """The questions the look was asked about one rendered page of the file `name`."""
    asked: list[str] = []

    async def look_at(_picture: Picture, words: str, **_: object) -> str:
        asked.append(words)
        return '{"passed": true, "reason": "Readable."}'

    result = Generated(content="", verification=Verification(), images=["cGFnZQ=="])
    context = cast(ToolContext, SimpleNamespace(look_at=look_at))
    asyncio.run(inspect_images(result, context, name, question))
    assert result.verification.layout == "passed"
    return asked


def test_a_workbooks_page_is_looked_at_as_its_print_render() -> None:
    [question] = looked("Are the header filters and frozen panes present?", "Pipeline.xlsx")

    assert "print" in question
    assert "never fail a page" in question
    assert "Are the header filters and frozen panes present?" in question


def test_a_word_or_pdf_page_is_never_failed_for_blank_space_below_its_text() -> None:
    for name in ("Globex renewal.docx", "Proposal.pdf"):
        [own] = looked("Is the pricing table readable?", name)
        [default] = looked("", name)

        for question in (own, default):
            assert "blank space below the text" in question.lower()
            assert "slide" not in question
        assert "Is the pricing table readable?" in own


def test_a_decks_slides_are_asked_their_question_as_slides() -> None:
    [question] = looked("Is the pricing table readable?", "Pitch.pptx")

    assert question.startswith("This is one slide of a deck")
    assert "Is the pricing table readable?" in question and "printed page" not in question


def test_a_decks_slide_is_checked_for_the_defects_a_slide_has() -> None:
    # Grok Bot's slides executor's "Render and check" list.
    [question] = looked("", "Pitch.pptx")

    for defect in ("overflows", "cut off", "contrast", "crowded", "too small", "Click to add text"):
        assert defect in question
    # A table's header row of empty cells, a blank coloured band over the figures, passed the look
    # (PR #262's run).
    assert "a table row or header band with no text" in question
    # Asked to fail "one left mostly empty", the look failed every title slide and every slide
    # of three bullets, so no deck could pass (run 2026-11-09-13-32-04-8373).
    assert "mostly empty" not in question
    assert "never fail a slide for the space around its text" in question


def test_a_slot_kept_for_the_users_picture_is_no_defect() -> None:
    # The user asked for room for their product photo; the slide's "Product photo" line and its
    # empty picture slot were failed as template text, so the deck went out Unfinished (PR #262's
    # third run).
    [question] = looked("", "Pitch.pptx")

    assert "kept for the user's picture" in question
    assert "Product photo" in question


def test_every_slide_is_looked_at_and_each_failing_one_is_named() -> None:
    answers = iter(
        [
            '{"passed": false, "reason": "The title runs off the slide."}',
            '{"passed": true, "reason": "Fine."}',
            '{"passed": false, "reason": "Grey text on grey."}',
        ]
    )

    async def look_at(_picture: Picture, _words: str, **_: object) -> str:
        return next(answers)

    result = Generated(content="", verification=Verification(), images=["cGFnZQ=="] * 3)
    context = cast(ToolContext, SimpleNamespace(look_at=look_at))
    asyncio.run(inspect_images(result, context, "Recap.pptx"))

    assert result.verification.layout == "failed"
    assert result.verification.warnings == [
        "Slide 1: The title runs off the slide.",
        "Slide 3: Grey text on grey.",
    ]


def _looked_at(name: str, answers: list[str | Exception]) -> tuple[Generated, int]:
    """The result of looking at as many pages of `name` as `answers`, each answered in turn (an
    exception raised), and how many were looked at."""
    told = iter(answers)
    asked = 0

    async def look_at(_picture: Picture, _words: str, **_: object) -> str:
        nonlocal asked
        asked += 1
        answer = next(told)
        if isinstance(answer, Exception):
            raise answer
        return answer

    result = Generated(content="", verification=Verification(), images=["cGFnZQ=="] * len(answers))
    context = cast(ToolContext, SimpleNamespace(look_at=look_at))
    asyncio.run(inspect_images(result, context, name))
    return result, asked


def test_a_look_that_fails_partway_keeps_the_slides_it_already_failed() -> None:
    failed = '{"passed": false, "reason": "Text runs over the title."}'
    result, _ = _looked_at("Recap.pptx", [failed, LookFailed("The model is busy.")])

    assert result.verification.layout == "failed"
    assert result.verification.warnings[0] == "Slide 1: Text runs over the title."


def test_a_documents_pages_stop_at_the_first_failed_page() -> None:
    # Only a deck's fix pass needs every failing page named; a 40-page PDF isn't looked at 40
    # times once a page failed.
    failed = '{"passed": false, "reason": "The table is cut off."}'
    result, asked = _looked_at("Report.pdf", [failed, failed, failed])

    assert asked == 1
    assert result.verification.warnings == ["Page 1: The table is cut off."]


def test_a_slide_is_checked_against_its_title_and_alone() -> None:
    # Recap slide 4 on Comparison ran three lines over its title and passed; a whole-deck question
    # ("do the slides read as one story?") failed every slide as "only this one slide is visible".
    [question] = looked("Do the slides read as one story?", "Pitch.pptx")

    assert "over the title" in question
    assert "only this slide" in question


def _asked_about(question: str, slides: int) -> list[str]:
    """What the look was asked of each slide it looked at, for `question` over a deck of
    `slides` slides."""
    asked: list[str] = []

    async def look_at(_picture: Picture, words: str, **_: object) -> str:
        asked.append(words)
        return '{"passed": true, "reason": "Fine."}'

    result = Generated(content="", verification=Verification(), images=["cGFnZQ=="] * slides)
    context = cast(ToolContext, SimpleNamespace(look_at=look_at))
    asyncio.run(inspect_images(result, context, "Recap.pptx", question))
    return asked


def test_a_question_naming_slides_is_asked_of_those_slides_alone() -> None:
    # "Is slide 2's chart readable?" failed slides 1 and 3, which have no chart, and the correct
    # deck went out Unfinished (PR #262's third run); told to pass a slide it wasn't about, the
    # look still failed slide 1 "The question is about slide 3, but the screenshot shows slide 1"
    # (this round's run).
    [asked] = _asked_about("Slide 3 only: is the win-rate chart readable?", 4)
    named = _asked_about("Do slides 2-3 and slide 5 read cleanly?", 6)

    assert "slide 3 of 4" in asked
    looked_at = [next(n for n in range(1, 7) if f"slide {n} of 6" in said) for said in named]
    assert looked_at == [2, 3, 5]


def test_a_question_naming_no_slide_is_asked_of_each_slide_by_its_number() -> None:
    asked = _asked_about("Is every chart readable?", 3)

    assert ["slide 1 of 3" in asked[0], "slide 2 of 3" in asked[1], "slide 3 of 3" in asked[2]] == [
        True,
        True,
        True,
    ]


def test_a_storyboards_slides_are_never_failed_for_their_plan_text() -> None:
    asked: list[str] = []

    async def look_at(_picture: Picture, words: str, **_: object) -> str:
        asked.append(words)
        return '{"passed": true, "reason": "Fine."}'

    result = Generated(content="", verification=Verification(), images=["cGFnZQ=="])
    context = cast(ToolContext, SimpleNamespace(look_at=look_at))
    asyncio.run(inspect_images(result, context, "Recap.pptx", storyboard=True))

    assert "storyboard" in asked[0]
    assert "never fail it for that plan text" in asked[0]


def test_a_picture_in_its_slot_is_the_slides_own() -> None:
    # A slide now holds the user's photo in its picture placeholder: a look that took the picture
    # for a defect would leave every pictured deck Unfinished.
    [question] = looked("", "Pitch.pptx")

    assert "A picture filling its frame is the slide's own picture" in question


def _checked_deck(slide_text: list[str], *, storyboard: bool = False) -> Verification:
    """A deck's checks after its every slide's look passed, its slides reading `slide_text`."""

    async def look_at(_picture: Picture, _words: str, **_: object) -> str:
        return '{"passed": true, "reason": "Fine."}'

    result = Generated(
        content="",
        verification=Verification(),
        images=["cGFnZQ=="] * len(slide_text),
        slide_text=slide_text,
    )
    context = cast(ToolContext, SimpleNamespace(look_at=look_at))
    asyncio.run(inspect_images(result, context, "Order.pptx", storyboard=storyboard))
    return result.verification


def test_a_finished_decks_bracketed_placeholder_text_fails_it_naming_each_slide() -> None:
    # PR #276's real-app run: the last slide kept "[quantities]" and its look passed it, though an
    # earlier look had failed that slide for it.
    checks = _checked_deck(
        [
            "Order for Acme",
            "Ship [quantities] by March\nItem\n[Customer name]",
            "Win rate 31% [1]",
            "Next steps\n[TBD]",
        ]
    )

    assert checks.outcome == "failed"
    assert checks.warnings == [
        "Slide 2: placeholder text left: [quantities], [Customer name]",
        "Slide 4: placeholder text left: [TBD]",
    ]


def test_a_numbered_citation_is_no_placeholder() -> None:
    checks = _checked_deck(["Win rate 31% [1]", "Churn fell [12], [3, 4]"])

    assert checks.outcome == "passed"
    assert checks.warnings == []


def test_a_storyboard_is_never_failed_for_bracketed_plan_text() -> None:
    checks = _checked_deck(["[Chart: win rate by quarter]"], storyboard=True)

    assert checks.outcome == "passed"


def test_a_decks_placeholder_text_fails_it_even_when_its_slides_could_not_be_looked_at() -> None:
    result = Generated(content="", verification=Verification(), slide_text=["Ship [quantities]"])
    context = cast(ToolContext, SimpleNamespace(look_at=None))
    asyncio.run(inspect_images(result, context, "Order.pptx"))

    assert result.verification.outcome == "failed"
    assert result.verification.warnings == ["Slide 1: placeholder text left: [quantities]"]
