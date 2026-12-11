"""Messaging callbacks route by exact opaque paths and preserve provider proof for the Profile."""

import json
from collections.abc import Iterator
from contextlib import ExitStack

import pytest
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from atlas import paths
from tests.fakes.unix_server import serve_on_socket, short_dir
from tests.gateway.servers import Server

ROUTE_ID = "a" * 32


@pytest.fixture
def messaging_gateway(server: Server) -> Iterator[TestClient]:
    def profile(name: str) -> Starlette:
        async def callback(request: Request) -> JSONResponse:
            return JSONResponse(
                {
                    "profile": name,
                    "body": (await request.body()).decode(),
                    "query": request.url.query,
                    "method": request.method,
                    "twilio": request.headers.get("x-twilio-signature"),
                    "meta": request.headers.get("x-hub-signature-256"),
                    "authorization": request.headers.get("authorization"),
                    "device": request.headers.get("x-atlas-device"),
                }
            )

        return Starlette(
            routes=[Route("/events/{provider}/{route}", callback, methods=["GET", "POST"])]
        )

    document = json.loads(server.registry.read_text())
    document["source_events"] = {
        provider: {ROUTE_ID: {"profile": "alice", "connection_id": "c-1"}}
        for provider in ("twilio", "whatsapp_business")
    }
    server.registry.write_text(json.dumps(document))
    with short_dir() as sockets, ExitStack() as serving:
        for name in ("alice", "bob"):
            serving.enter_context(
                serve_on_socket(profile(name), paths.profile_socket(name, sockets))
            )
        server.sockets = sockets
        with server.gateway() as gateway:
            yield gateway


@pytest.mark.parametrize("provider", ["twilio", "whatsapp_business"])
def test_messaging_posts_preserve_raw_body_query_and_proof_without_body_selected_routing(
    messaging_gateway: TestClient,
    provider: str,
) -> None:
    response = messaging_gateway.post(
        f"/events/{provider}/{ROUTE_ID}?profile=bob&proof=a%2Bb%2520c",
        content=b'{ "profile": "bob", "message": "unchanged" }',
        headers={
            "x-twilio-signature": "twilio-proof",
            "x-hub-signature-256": "sha256=meta-proof",
            "authorization": "Bearer provider-jwt",
            "x-atlas-device": "spoofed-device",
        },
    )
    assert response.status_code == 200
    assert response.json() == {
        "profile": "alice",
        "body": '{ "profile": "bob", "message": "unchanged" }',
        "query": "profile=bob&proof=a%2Bb%2520c",
        "method": "POST",
        "twilio": "twilio-proof",
        "meta": "sha256=meta-proof",
        "authorization": "Bearer provider-jwt",
        "device": None,
    }


def test_whatsapp_challenge_get_reaches_only_the_bound_profile(
    messaging_gateway: TestClient,
) -> None:
    response = messaging_gateway.get(
        f"/events/whatsapp_business/{ROUTE_ID}?hub.mode=subscribe&hub.verify_token=private&hub.challenge=a%2Bb",
    )
    assert response.status_code == 200
    assert response.json()["profile"] == "alice"
    assert response.json()["method"] == "GET"
    assert (
        response.json()["query"]
        == "hub.mode=subscribe&hub.verify_token=private&hub.challenge=a%2Bb"
    )


@pytest.mark.parametrize("provider", ["twilio", "whatsapp_business"])
def test_unknown_messaging_routes_and_oversized_posts_do_not_reach_a_profile(
    messaging_gateway: TestClient,
    provider: str,
) -> None:
    assert messaging_gateway.post(f"/events/{provider}/" + "b" * 32).status_code == 404
    assert (
        messaging_gateway.post(
            f"/events/{provider}/{ROUTE_ID}", content=b"x" * (256 * 1024 + 1)
        ).status_code
        == 413
    )


@pytest.mark.parametrize(
    "path",
    [
        "/events/twilio/" + ROUTE_ID,
        "/events/graph/" + ROUTE_ID,
        "/events/whatsapp_business/short",
        "/events/whatsapp_business/" + "A" * 32,
        "/events/whatsapp_business/" + ROUTE_ID + "/extra",
        "/events/whatsapp_business/" + ROUTE_ID + "/",
    ],
)
def test_no_other_unauthenticated_get_is_opened(messaging_gateway: TestClient, path: str) -> None:
    assert messaging_gateway.get(path).status_code == 401
