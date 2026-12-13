"""Tests for Google Docs, Sheets and Slides direct API reads (`google_documents`)."""

from typing import Any

import httpx
import pytest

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
