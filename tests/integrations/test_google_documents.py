"""Tests for Google Docs, Sheets and Slides direct API reads (`google_documents`)."""

import io
import json
from typing import Any

import httpx
import pytest
from PIL import Image
from reportlab.pdfgen import canvas

from atlas.integrations import google_documents
from atlas.integrations.errors import ProviderError
from atlas.integrations.google_drive import GOOGLE_SLIDES

type Json = dict[str, Any]


def _one_platform_invalid_fields(request: httpx.Request) -> httpx.Response | None:
    fields = request.url.params.get("fields", "")
    if "/" in fields:
        return httpx.Response(
            400,
            json={
                "error": {
                    "code": 400,
                    "message": "Invalid field selection",
                    "status": "INVALID_ARGUMENT",
                }
            },
        )
    return None


@pytest.mark.anyio
async def test_doc_text_avoids_invalid_slash_fields_and_reads_nested_tabs_and_tables() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if (invalid := _one_platform_invalid_fields(request)) is not None:
            return invalid
        innermost_cell = {
            "content": [{"paragraph": {"elements": [{"textRun": {"content": "Deep cell\n"}}]}}]
        }
        mid_table = {"table": {"tableRows": [{"tableCells": [innermost_cell]}]}}
        outer_table = {"table": {"tableRows": [{"tableCells": [{"content": [mid_table]}]}]}}
        deep_tab = {
            "tabProperties": {"title": "Level 3"},
            "documentTab": {"body": {"content": [outer_table]}},
        }
        mid_tab = {
            "tabProperties": {"title": "Level 2"},
            "documentTab": {
                "body": {
                    "content": [
                        {"paragraph": {"elements": [{"textRun": {"content": "Mid text\n"}}]}}
                    ]
                }
            },
            "childTabs": [deep_tab],
        }
        root_tab = {
            "tabProperties": {"title": "Overview"},
            "documentTab": {
                "body": {
                    "content": [
                        {
                            "paragraph": {
                                "paragraphStyle": {"namedStyleType": "HEADING_1"},
                                "elements": [{"textRun": {"content": "Plan\n"}}],
                            }
                        }
                    ]
                }
            },
            "childTabs": [mid_tab],
        }
        return httpx.Response(200, json={"tabs": [root_tab]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        text = await google_documents.doc_text(http, "tok", "doc-1")

    assert len(seen) == 1
    assert seen[0].url.params.get("includeTabsContent") == "true"
    assert "/" not in seen[0].url.params.get("fields", "")
    assert "Tab: Overview\n# Plan" in text
    assert "Tab: Level 2\nMid text" in text
    assert "Tab: Level 3\n| | Deep cell | |" in text


@pytest.mark.anyio
async def test_slides_text_avoids_invalid_slash_fields_and_reads_nested_groups() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if (invalid := _one_platform_invalid_fields(request)) is not None:
            return invalid
        leaf: Json = {"shape": {"text": {"textElements": [{"textRun": {"content": "Deep box"}}]}}}
        nested: Json = {"elementGroup": {"children": [leaf]}}
        for _ in range(3):
            nested = {"elementGroup": {"children": [nested]}}
        slide: Json = {
            "pageElements": [nested],
            "slideProperties": {
                "notesPage": {
                    "notesProperties": {"speakerNotesObjectId": "notes-1"},
                    "pageElements": [
                        {
                            "objectId": "notes-1",
                            "shape": {
                                "text": {"textElements": [{"textRun": {"content": "Key note"}}]}
                            },
                        }
                    ],
                }
            },
        }
        return httpx.Response(200, json={"slides": [slide]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        text = await google_documents.slides_text(http, "tok", "deck-1")

    assert len(seen) == 1
    assert "/" not in seen[0].url.params.get("fields", "")
    assert text == "Slide 1\nDeep box\nNotes: Key note"


@pytest.mark.anyio
async def test_doc_and_slides_text_surface_http_400_instead_of_not_found() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "code": 400,
                    "message": "Invalid field selection",
                    "status": "INVALID_ARGUMENT",
                }
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(ProviderError) as doc_error:
            await google_documents.doc_text(http, "tok", "doc-1")
        with pytest.raises(ProviderError) as slides_error:
            await google_documents.slides_text(http, "tok", "deck-1")

    assert doc_error.value.kind == "failed"
    assert doc_error.value.status == 400
    assert slides_error.value.kind == "failed"
    assert slides_error.value.status == 400


@pytest.mark.anyio
async def test_item_probing_still_treats_http_400_as_wrong_app() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host in ("docs.googleapis.com", "sheets.googleapis.com"):
            return httpx.Response(
                400,
                json={"error": {"code": 400, "message": "Operation not supported for this file"}},
            )
        return httpx.Response(200, json={"title": "Q4 Deck"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        found = await google_documents.item(http, "tok", "deck-1")

    assert found is not None
    assert (found.name, found.mime_type) == ("Q4 Deck", GOOGLE_SLIDES)


@pytest.mark.anyio
async def test_doc_text_handles_empty_success_body() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        assert await google_documents.doc_text(http, "tok", "doc-1") == ""


@pytest.mark.parametrize(
    ("count", "expected"),
    [(-1, False), (0, False), (1, True), (2, True), (3, False), (10, False)],
)
def test_should_skip_outline_for_one_or_two_slide_edits(count: int, expected: bool) -> None:
    assert google_documents.should_skip_outline(count) is expected


def test_build_duplicate_slide_request_handles_optional_position_and_validation() -> None:
    plain = google_documents.build_duplicate_slide_request("slide_a")
    assert len(plain) == 1
    assert plain[0]["duplicateObject"]["objectId"] == "slide_a"
    assert plain[0]["duplicateObject"]["objectIds"] == {"slide_a": "slide_a_copy"}

    moved = google_documents.build_duplicate_slide_request(
        "slide_a", 2, new_object_id="slide_q4_copy"
    )
    assert len(moved) == 2
    assert moved[0]["duplicateObject"]["objectIds"] == {"slide_a": "slide_q4_copy"}
    assert moved[1] == {
        "updateSlidesPosition": {"slideObjectIds": ["slide_q4_copy"], "insertionIndex": 2}
    }

    with pytest.raises(ValueError, match="object_id"):
        google_documents.build_duplicate_slide_request("  ")
    with pytest.raises(ValueError, match="insertion_index"):
        google_documents.build_duplicate_slide_request("slide_a", -1)


def test_build_in_place_slide_edit_requests_scopes_replacements_and_elements() -> None:
    reqs = google_documents.build_in_place_slide_edit_requests(
        "slide_1",
        {"{{TITLE}}": "Q4 Operating Plan", "{{OWNER}}": "Atlas"},
        element_updates={"box_1": "Updated bullets", "box_2": ""},
    )
    assert reqs[0] == {
        "replaceAllText": {
            "containsText": {"text": "{{TITLE}}", "matchCase": True},
            "replaceText": "Q4 Operating Plan",
            "pageObjectIds": ["slide_1"],
        }
    }
    assert reqs[1]["replaceAllText"]["pageObjectIds"] == ["slide_1"]
    assert reqs[2] == {"deleteText": {"objectId": "box_1", "textRange": {"type": "ALL"}}}
    assert reqs[3] == {
        "insertText": {"objectId": "box_1", "insertionIndex": 0, "text": "Updated bullets"}
    }
    assert reqs[4] == {"deleteText": {"objectId": "box_2", "textRange": {"type": "ALL"}}}
    assert len(reqs) == 5


def test_build_in_place_slide_edit_requests_duplicates_then_edits_new_slide() -> None:
    reqs = google_documents.build_in_place_slide_edit_requests(
        "template_slide",
        {"{{METRIC}}": "$4.2M ARR"},
        duplicate_at=3,
        new_slide_object_id="slide_dup_3",
    )
    assert "duplicateObject" in reqs[0]
    assert reqs[1] == {
        "updateSlidesPosition": {"slideObjectIds": ["slide_dup_3"], "insertionIndex": 3}
    }
    assert reqs[2]["replaceAllText"]["pageObjectIds"] == ["slide_dup_3"]
    assert reqs[2]["replaceAllText"]["replaceText"] == "$4.2M ARR"


@pytest.mark.anyio
async def test_batch_update_slides_sends_requests_and_revision_guard() -> None:
    captured: list[Json] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path.endswith("/presentations/deck-99:batchUpdate")
        captured.append(json.loads(request.content.decode()))
        return httpx.Response(200, json={"presentationId": "deck-99", "replies": [{}]})

    reqs = google_documents.build_in_place_slide_edit_requests("s1", {"{{X}}": "Y"})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        reply = await google_documents.batch_update_slides(
            http, "tok", "deck-99", reqs, required_revision_id="rev-42"
        )

    assert reply["presentationId"] == "deck-99"
    assert captured[0]["writeControl"] == {"requiredRevisionId": "rev-42"}
    assert captured[0]["requests"] == reqs


def test_extract_deck_style_from_html_reference() -> None:
    html = """
    <html>
      <head>
        <style>
          :root {
            --background: #0B2A4A;
            --primary: #4FC3F7;
            --accent: #F59E0B;
            --text: #FFFFFF;
            --font-heading: "Plus Jakarta Sans", sans-serif;
            --font-body: "IBM Plex Sans", sans-serif;
          }
        </style>
      </head>
      <body><h1>Quarterly Review</h1></body>
    </html>
    """
    style = google_documents.extract_deck_style_from_reference(html)
    assert style == google_documents.ReferenceDeckStyle(
        background_hex="#0B2A4A",
        primary_hex="#4FC3F7",
        accent_hex="#F59E0B",
        text_hex="#FFFFFF",
        heading_font="Plus Jakarta Sans",
        body_font="IBM Plex Sans",
        source_kind="html",
    )


def _make_sample_slide_image(fmt: str) -> bytes:
    img = Image.new("RGB", (120, 80), (11, 42, 74))
    for x in range(20, 100):
        for y in range(20, 45):
            img.putpixel((x, y), (79, 195, 247))
    for x in range(20, 60):
        for y in range(50, 68):
            img.putpixel((x, y), (245, 158, 11))
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
def test_extract_deck_style_from_image_reference(fmt: str) -> None:
    style = google_documents.extract_deck_style_from_reference(_make_sample_slide_image(fmt))
    assert style.source_kind == "image"
    assert style.background_hex.startswith("#") and len(style.background_hex) == 7
    assert style.primary_hex != style.background_hex
    assert style.accent_hex != style.background_hex
    assert style.text_hex == "#FFFFFF"


def test_extract_deck_style_from_pdf_reference() -> None:
    buf = io.BytesIO()
    doc = canvas.Canvas(buf, pagesize=(640, 360))
    doc.setFillColorRGB(1.0, 1.0, 1.0)
    doc.rect(0, 0, 640, 360, fill=1, stroke=0)
    doc.setFillColorRGB(0.04, 0.34, 0.82)
    doc.rect(40, 280, 560, 40, fill=1, stroke=0)
    doc.setFillColorRGB(0.92, 0.45, 0.08)
    doc.rect(40, 220, 200, 30, fill=1, stroke=0)
    doc.setFillColorRGB(0.12, 0.16, 0.22)
    doc.setFont("Helvetica-Bold", 24)
    doc.drawString(48, 292, "Executive Summary")
    doc.setFont("Helvetica", 12)
    doc.drawString(48, 180, "Revenue rose 24% year over year.")
    doc.save()

    style = google_documents.extract_deck_style_from_reference(buf.getvalue())
    assert style.source_kind == "pdf"
    assert style.background_hex == "#FFFFFF"
    assert style.heading_font == "Helvetica"
    assert style.body_font == "Helvetica"
    assert style.primary_hex != "#FFFFFF"
    assert style.accent_hex != "#FFFFFF"


def test_extract_deck_style_from_google_slides_json_reference() -> None:
    presentation: Json = {
        "presentationId": "deck-ref",
        "masters": [
            {
                "pageProperties": {
                    "pageBackgroundFill": {
                        "solidFill": {
                            "color": {"rgbColor": {"red": 0.04, "green": 0.16, "blue": 0.29}}
                        }
                    },
                    "colorScheme": {
                        "colors": [
                            {
                                "type": "LIGHT1",
                                "color": {"rgbColor": {"red": 1.0, "green": 1.0, "blue": 1.0}},
                            },
                            {
                                "type": "ACCENT1",
                                "color": {"rgbColor": {"red": 0.31, "green": 0.76, "blue": 0.97}},
                            },
                            {
                                "type": "ACCENT2",
                                "color": {"rgbColor": {"red": 0.96, "green": 0.62, "blue": 0.04}},
                            },
                        ]
                    },
                }
            }
        ],
        "slides": [
            {
                "pageElements": [
                    {
                        "shape": {
                            "placeholder": {"type": "TITLE"},
                            "text": {
                                "textElements": [
                                    {
                                        "textRun": {
                                            "content": "Annual Plan",
                                            "style": {
                                                "fontFamily": "Montserrat",
                                                "fontSize": {"magnitude": 32, "unit": "PT"},
                                            },
                                        }
                                    }
                                ]
                            },
                        }
                    },
                    {
                        "shape": {
                            "placeholder": {"type": "BODY"},
                            "text": {
                                "textElements": [
                                    {
                                        "textRun": {
                                            "content": "Key priorities",
                                            "style": {
                                                "fontFamily": "Source Sans 3",
                                                "fontSize": {"magnitude": 14, "unit": "PT"},
                                            },
                                        }
                                    }
                                ]
                            },
                        }
                    },
                ]
            }
        ],
    }

    style = google_documents.extract_deck_style_from_reference(presentation)
    assert style.source_kind == "google_slides"
    assert style.background_hex == "#0A294A"
    assert style.primary_hex == "#4FC2F7"
    assert style.accent_hex == "#F59E0A"
    assert style.text_hex == "#FFFFFF"
    assert style.heading_font == "Montserrat"
    assert style.body_font == "Source Sans 3"

    from_json_str = google_documents.extract_deck_style_from_reference(json.dumps(presentation))
    assert from_json_str == style
