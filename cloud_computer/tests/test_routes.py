"""The route table declares every route the service serves, once, and the guard serves no other."""

import types
from pathlib import Path
from typing import Any, Union, cast, get_args, get_origin

from fastapi import FastAPI, WebSocketDisconnect
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from pydantic import BaseModel
from starlette.routing import WebSocketRoute

from cloud_computer.routes import ROUTES
from tests.conftest import service_on


def _registered(data_dir: Path) -> dict[str, APIRoute]:
    app = cast(FastAPI, service_on(data_dir).app)
    return {route.path: route for route in app.routes if isinstance(route, APIRoute)}


def _models(annotation: Any) -> tuple[type[BaseModel], ...]:
    if get_origin(annotation) in (Union, types.UnionType):
        return tuple(model for each in get_args(annotation) for model in _models(each))
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return (annotation,)
    return ()


# Browser routes under no control of the browser, each with why. A new browser route is input
# (`_acts`, `_browser`) or reads (`_reads`); this list only shrinks.
UNCONTROLLED = {
    "/browser/release": "the user deciding a page their task parked",
    "/parked/release": "the user deciding a page their task parked",
    "/parked/show": "the user deciding a page their task parked",
    "/computer/screenshot": "a capture, which takes control itself (captures.py)",
    "/computer/page-pdf": "a capture, which takes control itself (captures.py)",
    "/screen/teaching/start": "the user's own demonstration on the Screen",
    "/screen/teaching/status": "the user's own demonstration on the Screen",
    "/screen/teaching/finish": "the user's own demonstration on the Screen",
    "/screen/teaching/delete": "the user's own demonstration on the Screen",
}


def test_every_route_the_service_registers_is_declared_and_no_other(data_dir: Path) -> None:
    registered = _registered(data_dir)

    assert sorted(registered) == sorted(ROUTES), (
        "declare each route the service serves once in cloud_computer/routes.py's table, and"
        " serve every route it declares"
    )
    for path, route in registered.items():
        assert route.methods == {ROUTES[path].method}, (
            f"{path}: serve it with the method its line in routes.py declares"
        )


def test_every_websocket_refuses_a_caller_without_the_key(data_dir: Path) -> None:
    app = cast(FastAPI, service_on(data_dir).app)
    # Starlette's own route class, so a socket added by `app.router.add_websocket_route` counts.
    sockets = sorted(route.path for route in app.routes if isinstance(route, WebSocketRoute))
    callers = {
        "no key": TestClient(app),
        "a wrong key": TestClient(app, headers={"Authorization": "Bearer not-the-key"}),
    }

    def accepted(caller: TestClient, path: str) -> bool:
        try:
            with caller.websocket_connect(path):
                return True
        except WebSocketDisconnect as refused:
            return refused.code != 4403

    assert sockets, "no WebSocket found: the service serves /screen and /tunnel"
    assert {
        (who, path) for who, caller in callers.items() for path in sockets if accepted(caller, path)
    } == set(), (
        "WebSockets pass by the HTTP guard: check the cloud computer's key in the route itself"
        " (keys.matches) and close with 4403, as /tunnel does"
    )
