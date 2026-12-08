"""Every HTTP answer of the engine, JSON, a refusal, an error or a page, tells a browser to read it
as the type it says it is, to let no other site load it, and to give it no camera, microphone or
other device: no page the engine serves uses one."""

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

_ANY = "0123456789abcdef0123456789abcdef"


@pytest.mark.parametrize(
    ("method", "path", "with_token", "status"),
    [
        ("GET", "/health", True, 200),
        ("GET", "/client/compatibility", True, 200),
        ("GET", "/health", False, 401),
        ("GET", "/no-such-route", True, 404),
        ("GET", "/canvases/no-such-file", True, 404),
        ("POST", "/client/debug-report?words=<script>alert(1)</script>", True, 422),
        ("GET", "/?state=bad&code=x", False, 400),
        ("GET", f"/connect/acme.{_ANY}{_ANY}", False, 400),
    ],
)
def test_every_answer_is_read_as_its_type_and_kept_to_the_engine(
    client: TestClient,
    browser: TestClient,
    method: str,
    path: str,
    with_token: bool,
    status: int,
) -> None:
    answer = (client if with_token else browser).request(method, path)

    assert answer.status_code == status, answer.text
    assert not answer.content or answer.headers.get("content-type"), "a body of no stated type"
    assert answer.headers.get("x-content-type-options") == "nosniff"
    assert answer.headers.get("cross-origin-resource-policy") == "same-origin"
    denied = answer.headers.get("permissions-policy", "")
    for feature in ("camera", "microphone", "geolocation", "display-capture", "usb"):
        assert f"{feature}=()" in denied, denied


def test_a_refused_input_is_named_by_where_it_was_never_repeated(client: TestClient) -> None:
    script = "<script>alert(1)</script>"

    refused = client.post("/client/debug-report", params={"words": script})

    assert refused.status_code == 422
    assert refused.headers["content-type"] == "application/json"
    assert refused.headers["x-content-type-options"] == "nosniff"
    assert "alert(1)" not in refused.text
    assert refused.json() == {
        "detail": [
            {
                "type": "bool_parsing",
                "loc": ["query", "words"],
                "msg": "Input should be a valid boolean, unable to interpret input",
            }
        ]
    }


@pytest.mark.parametrize(
    ("method", "path", "media_types"),
    [
        ("get", "/", {"text/html"}),
        ("get", "/oauth/callback", {"text/html"}),
        ("get", "/connect/{token}", {"text/html"}),
        ("get", "/shared/{link}", {"text/html", "*/*"}),
        ("get", "/canvases/{file_id}", {"text/html"}),
        ("post", "/client/debug-report", {"application/zip"}),
        ("post", "/events/twilio/{route}", {"application/xml"}),
        ("get", "/events/whatsapp_business/{route}", {"text/plain"}),
        ("post", "/events/graph/{route}", {"application/json", "text/plain"}),
        ("post", "/model-relay/{named}/v1/responses", {"application/json", "text/event-stream"}),
        ("post", "/model-relay/{named}/v1/messages", {"application/json", "text/event-stream"}),
    ],
)
def test_a_page_a_download_or_a_callback_is_described_as_what_it_answers(
    client: TestClient, method: str, path: str, media_types: set[str]
) -> None:
    app = client.app
    assert isinstance(app, FastAPI)

    described: dict[str, Any] = app.openapi()["paths"][path][method]["responses"]["200"]

    assert set(described.get("content", {})) == media_types, described
