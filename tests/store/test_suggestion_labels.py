"""A suggestion's label is said aloud as shown, so one too long is cut between words, never inside
one (live 2026-11-25: "Compare tightened NDA with 5 May agreem…" on a Rolodex page, ESO-483)."""

from atlas.store.day_starters import LABEL_CHARS as STARTER_CHARS
from atlas.store.day_starters import written
from atlas.store.page_suggestions import LABEL_CHARS, cut_label, suggestions


def test_a_long_page_suggestion_is_cut_between_words() -> None:
    [one] = suggestions(
        [
            {
                "icon": "doc",
                "label": "Compare tightened NDA with 5 May agreement",
                "ask": "Compare the tightened NDA with the 5 May agreement.",
            }
        ]
    )

    assert one.label == "Compare tightened NDA with 5 May…"
    assert len(one.label) <= LABEL_CHARS


def test_a_label_that_fits_is_left_whole() -> None:
    assert cut_label("Draft Sasha's breakage plan", LABEL_CHARS) == "Draft Sasha's breakage plan"


def test_a_single_word_too_long_for_the_line_is_still_cut() -> None:
    assert cut_label("x" * 50, 10) == "x" * 9 + "…"


def test_a_long_starter_label_is_cut_between_words() -> None:
    [chip] = written(
        {
            "to_try": [
                {
                    "icon": "people",
                    "label": "Prepare for Thursday's procurement review",
                    "starts": "Prepare me for",
                }
            ]
        },
        (),
    ).to_try

    assert chip.label == "Prepare for Thursday's…"
    assert len(chip.label) <= STARTER_CHARS


def test_a_long_word_after_a_short_one_is_cut_inside_it_rather_than_left_out() -> None:
    label = cut_label("A verylongwordthatfillsthewholeline today", 20)

    assert label == "A verylongwordthatf…"
    assert len(label) == 20
