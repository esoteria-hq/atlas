"""A plan item's note reaches the app in the rep's words: its sentences naming a tool, written for
the model, are left out (live 2026-10-20 a note named `WriteDocument` and `WriteFile`)."""

from atlas.api.task_views import todo_page


def test_a_plan_note_keeps_only_its_sentences_for_the_rep() -> None:
    page = todo_page(
        {
            "revision": 1,
            "total": 1,
            "counts": {"blocked": 1},
            "offset": 0,
            "next_offset": None,
            "items": [
                {
                    "id": "make",
                    "text": "Make the deals dashboard",
                    "status": "blocked",
                    "note": "WriteDocument returned 'Not run yet' four times. "
                    "The dashboard couldn't be saved as a file.",
                }
            ],
        }
    )
    assert page.items[0].note == "The dashboard couldn't be saved as a file."
