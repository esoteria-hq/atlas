"""A document's pages are looked at before Atlas calls it finished, each as the kind of page it
is."""

import asyncio
from types import SimpleNamespace
from typing import cast

from atlas.document_models import Generated, Verification
from atlas.pictures import Picture
from atlas.tools.document_looks import inspect_images
from atlas.tools.registry import LookFailed, ToolContext
from atlas.tools.tool_context import LookUnavailable


def looked(question: str, name: str) -> list[str]:
    asked: list[str] = []

    async def look_at(_picture: Picture, words: str, **_: object) -> str:
        asked.append(words)
        return '{"passed": true, "reason": "Readable."}'

    result = Generated(content="", verification=Verification(), images=["cGFnZQ=="])
    context = cast(ToolContext, SimpleNamespace(services=SimpleNamespace(look_at=look_at)))
    asyncio.run(inspect_images(result, context, name, question))
    assert result.verification.layout == "passed"
    return asked


def test_a_file_no_model_here_can_look_at_is_finished_saying_why_it_wasnt_looked_at() -> None:
    # On the user's Claude plan with no key, each deck's look failed, so it was "Not finished"
    # and Claude wrote it again, four times in one run (2026-12-07's engine log).
    async def look_at(_picture: Picture, _words: str, **_: object) -> str:
        raise LookUnavailable("On your Claude subscription this still needs an AI key.")

    # As the document worker hands it over: drawn, its look still to come.
    drawn = Verification(layout="unavailable", pages=1)
    result = Generated(content="", verification=drawn, images=["cGFnZQ=="])
    context = cast(ToolContext, SimpleNamespace(services=SimpleNamespace(look_at=look_at)))
    asyncio.run(inspect_images(result, context, "Pitch.pptx"))

    # Not sent marked Unfinished either (2026-12-07's run on a Claude plan with no key).
    assert result.verification.outcome == "passed"
    assert result.verification.warnings == [
        "Visual inspection is unavailable: On your Claude subscription this still needs an AI key."
    ]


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
    [question] = looked("", "Pitch.pptx")

    for defect in ("overflows", "cut off", "contrast", "crowded", "too small", "Click to add text"):
        assert defect in question
    assert "a table row or header band with no text" in question
    assert "mostly empty" not in question
    assert "never fail a slide for the space around its text" in question


def test_a_slot_kept_for_the_users_picture_is_no_defect() -> None:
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
    context = cast(ToolContext, SimpleNamespace(services=SimpleNamespace(look_at=look_at)))
    asyncio.run(inspect_images(result, context, "Recap.pptx"))

    assert result.verification.layout == "failed"
    assert result.verification.warnings == [
        "Slide 1: The title runs off the slide.",
        "Slide 3: Grey text on grey.",
    ]


def _looked_at(name: str, answers: list[str | Exception]) -> tuple[Generated, int]:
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
    context = cast(ToolContext, SimpleNamespace(services=SimpleNamespace(look_at=look_at)))
    asyncio.run(inspect_images(result, context, name))
    return result, asked


def test_a_look_that_fails_partway_keeps_the_slides_it_already_failed() -> None:
    failed = '{"passed": false, "reason": "Text runs over the title."}'
    result, _ = _looked_at("Recap.pptx", [failed, LookFailed("The model is busy.")])

    assert result.verification.layout == "failed"
    assert result.verification.warnings[0] == "Slide 1: Text runs over the title."


def test_a_documents_pages_stop_at_the_first_failed_page() -> None:
    failed = '{"passed": false, "reason": "The table is cut off."}'
    result, asked = _looked_at("Report.pdf", [failed, failed, failed])

    assert asked == 1
    assert result.verification.warnings == ["Page 1: The table is cut off."]


def test_a_slide_is_checked_against_its_title_and_alone() -> None:
    [question] = looked("Do the slides read as one story?", "Pitch.pptx")

    assert "over the title" in question
    assert "only this slide" in question


def _asked_about(question: str, slides: int) -> list[str]:
    asked: list[str] = []

    async def look_at(_picture: Picture, words: str, **_: object) -> str:
        asked.append(words)
        return '{"passed": true, "reason": "Fine."}'

    result = Generated(content="", verification=Verification(), images=["cGFnZQ=="] * slides)
    context = cast(ToolContext, SimpleNamespace(services=SimpleNamespace(look_at=look_at)))
    asyncio.run(inspect_images(result, context, "Recap.pptx", question))
    return asked


def test_a_question_naming_slides_is_asked_of_those_slides_alone() -> None:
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
    context = cast(ToolContext, SimpleNamespace(services=SimpleNamespace(look_at=look_at)))
    asyncio.run(inspect_images(result, context, "Recap.pptx", storyboard=True))

    assert "storyboard" in asked[0]
    assert "never fail it for that plan text" in asked[0]


def test_a_picture_in_its_slot_is_the_slides_own() -> None:
    [question] = looked("", "Pitch.pptx")

    assert "A picture filling its frame is the slide's own picture" in question


def _checked_deck(slide_text: list[str], *, storyboard: bool = False) -> Verification:
    async def look_at(_picture: Picture, _words: str, **_: object) -> str:
        return '{"passed": true, "reason": "Fine."}'

    result = Generated(
        content="",
        verification=Verification(),
        images=["cGFnZQ=="] * len(slide_text),
        slide_text=slide_text,
    )
    context = cast(ToolContext, SimpleNamespace(services=SimpleNamespace(look_at=look_at)))
    asyncio.run(inspect_images(result, context, "Order.pptx", storyboard=storyboard))
    return result.verification


def test_a_finished_decks_bracketed_placeholder_text_fails_it_naming_each_slide() -> None:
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
    context = cast(ToolContext, SimpleNamespace(services=SimpleNamespace(look_at=None)))
    asyncio.run(inspect_images(result, context, "Order.pptx"))

    assert result.verification.outcome == "failed"
    assert result.verification.warnings == ["Slide 1: placeholder text left: [quantities]"]
