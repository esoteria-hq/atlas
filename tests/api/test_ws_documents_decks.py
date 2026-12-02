"""A deck made natively: its result lists the layouts its slides can go on, an edit of a deck built
from a deck keeps that deck's look, and its title is written to the deck."""

import base64
import io
from typing import Any, cast

import pytest

from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.api.ws_document_cases import deck_words, masters
from tests.fakes.fake_openai import FakeOpenAI

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


def test_a_decks_result_lists_the_layouts_its_slides_can_go_on(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # The storyboard picks each slide's layout from the start deck's own (Grok Bot's slides
    # executor, "The storyboard phase"); a replacement reaches a slide's placeholders and notes.
    deck = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "recap.pptx",
            "source": {"skill": "pptx", "file_path": "templates/light.pptx"},
            "slides": [
                {
                    "layout": "Two Content",
                    "title": "Where we are",
                    "body": ["Acme in proposal"],
                    "placeholders": [["Globex stalled"]],
                    "notes": "Source: CRM, 2 Nov",
                }
            ],
        },
    )
    assert {"name": "Two Content", "placeholders": ["left body", "right body"]} in deck.result[
        "layouts"
    ], deck.result
    # Only a layout with a picture placeholder says so, the one a slide's picture goes on.
    assert {"name": "Picture with Caption", "placeholders": ["body"], "picture": True} in (
        deck.result["layouts"]
    ), deck.result
    edited = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "recap.pptx",
            "mode": "edit",
            "source": {"published_id": deck.result["file"]["id"]},
            "replacements": {"Globex stalled": "Globex signed", "2 Nov": "3 Nov"},
        },
    )
    assert "file" in edited.result, edited.result
    content = base64.b64decode(
        rpc.call("artifact.read", {"id": edited.result["file"]["id"]})["data"]
    )
    from pptx import Presentation

    [slide] = cast(list[Any], list(Presentation(io.BytesIO(content)).slides))
    assert slide.slide_layout.name == "Two Content"
    assert "Globex signed" in [s.text_frame.text for s in slide.shapes if s.has_text_frame]
    assert slide.notes_slide.notes_text_frame.text == "Source: CRM, 3 Nov"


def test_an_edit_of_a_deck_built_from_a_deck_keeps_that_decks_look(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # A deck built from another deck (the user's template, or its own earlier version) kept no
    # start file, so a later edit rebuilt it on python-pptx's blank deck: its masters, colours
    # and logos gone (PR #262's review).
    def read(result: dict[str, Any]) -> bytes:
        return base64.b64decode(rpc.call("artifact.read", {"id": result["file"]["id"]})["data"])

    slide = {
        "layout": "Two Content",
        "title": "Where",
        "body": ["Acme"],
        "placeholders": [["Globex"]],
    }
    template = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "brand.pptx",
            "source": {"skill": "pptx", "file_path": "templates/dark.pptx"},
            "slides": [slide],
        },
    )
    look = masters(read(template.result))
    built = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "recap.pptx",
            "mode": "create",
            "source": {"published_id": template.result["file"]["id"]},
            "slides": [slide],
        },
    )
    edited = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "recap.pptx",
            "mode": "edit",
            "source": {"published_id": built.result["file"]["id"]},
            "replacements": {"Globex": "Globex signed"},
        },
    )

    assert "file" in edited.result, edited.result
    assert masters(read(built.result)) == look
    assert masters(read(edited.result)) == look
    assert "Globex signed" in deck_words(read(edited.result))


def test_a_decks_title_is_written_to_the_deck(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    # Sweep prompt L11: the deck's title was dropped, so its own check failed every time.
    from pptx import Presentation

    deck = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "recap.pptx",
            "title": "Q3 Review and Q4 Priorities",
            "slides": [{"title": "Q3 results", "body": ["Bookings 1.2M vs 1.0M target"]}],
        },
    )
    assert "file" in deck.result, deck.result
    content = base64.b64decode(rpc.call("artifact.read", {"id": deck.result["file"]["id"]})["data"])
    assert Presentation(io.BytesIO(content)).core_properties.title == "Q3 Review and Q4 Priorities"
