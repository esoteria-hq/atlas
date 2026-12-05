"""The route table declares every route the service serves, once, and the guard serves no other."""

import inspect
import types
from pathlib import Path
from typing import Any, Union, cast, get_args, get_origin

from fastapi import FastAPI, WebSocketDisconnect
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from pydantic import BaseModel
from starlette.routing import WebSocketRoute

from cloud_computer.routes import ROUTES, Route
from tests.conftest import ASKER, service_on


def _registered(data_dir: Path) -> dict[str, APIRoute]:
    app = cast(FastAPI, service_on(data_dir).app)
    return {route.path: route for route in app.routes if isinstance(route, APIRoute)}


def _models(annotation: Any) -> tuple[type[BaseModel], ...]:
    """The models an endpoint's annotation names (`X`, `X | None`, `X | Y`); none for others."""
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
    "/screen/ticket": "opens the Screen for the user",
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


def test_each_route_declares_its_endpoints_request_and_answers(data_dir: Path) -> None:
    for path, route in _registered(data_dir).items():
        declared = ROUTES[path]
        signature = inspect.signature(route.endpoint)
        bodies = [
            model for each in signature.parameters.values() for model in _models(each.annotation)
        ]
        if bodies:  # an endpoint reading its body by hand declares the model it reads with
            assert bodies == [declared.request], (
                f"{path}: annotate the endpoint's body with the request model its line in"
                " routes.py declares, or change that line"
            )
        answers = _models(signature.return_annotation)
        if answers:  # one answering a raw response declares the models it answers with
            assert answers == declared.answers, (
                f"{path}: annotate the endpoint's answer with the models its line in routes.py"
                " declares, or change that line"
            )


def test_the_table_is_consistent() -> None:
    def problems(route: Route) -> list[str]:
        browser = route.surface == "browser"
        return [
            problem
            for problem, wrong in (
                ("under the browser's control without its browser", route.control != "none"
                 and not browser),
                ("takes a turn without its browser", route.takes_turn and not browser),
                ("restores or saves without its browser", (route.restores_browser
                 or route.saves_sign_ins) and not browser),
                ("paced on LinkedIn without a turn", route.linkedin != "none"
                 and not route.takes_turn),
                ("lands somewhere without acting", route.lands != "page"
                 and route.control != "acts"),
                ("checked first without a lease or a model", route.checked_first
                 and (route.lease == "none" or route.request is None)),
                ("a GET with a body or a lease", route.method == "GET"
                 and (route.request is not None or route.lease != "none")),
                ("served asleep yet counted as passive", route.asleep == "served"
                 and route.passive != "never"),
                ("a browser route under no control: declare it with _acts or _reads, or name it"
                 " in this test's UNCONTROLLED with why", browser and route.control == "none"
                 and route.path not in UNCONTROLLED),
            )
            if wrong
        ]  # fmt: skip

    assert {path: problems(route) for path, route in ROUTES.items() if problems(route)} == {}, (
        "fix each route's line in cloud_computer/routes.py as its problem below says"
    )
    stale = {
        path
        for path in UNCONTROLLED
        if path not in ROUTES or (ROUTES[path].surface, ROUTES[path].control) != ("browser", "none")
    }
    assert stale == set(), (
        "remove these from UNCONTROLLED: no longer browser routes under no control"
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


def test_a_route_nobody_declared_reaches_no_guard(data_dir: Path) -> None:
    client = service_on(data_dir)

    # An unreadable body would be refused before its lease, on a declared browser route.
    unknown = client.post("/browser/not-a-route", content=b"not json")
    # A wrong method would otherwise select (and start) the task's browser first.
    wrong_method = client.get("/browser/click", params=ASKER)

    assert unknown.status_code == 404
    assert wrong_method.status_code == 405
    assert client.post("/browser/click", content=b"not json").status_code == 422
