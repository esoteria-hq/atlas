"""Salesforce's batch requests, which AutomationBench doesn't simulate: a composite request, a
composite graph, and a collection of records to create or update. Each is run against the world
one request at a time, in order, with `@{reference.field}` filled in from earlier answers, and
answered as Salesforce answers it. AutomationBench can't roll back, so allOrNone only stops the
rest after a failure."""

import json
import re
from typing import Any, cast

import httpx

from evals.automationbench.calls import (
    App,
    Fetch,
    Json,
    answer,
    json_object,
    json_objects,
    one_call,
)

_REFERENCE = re.compile(r"@\{([A-Za-z0-9_]+)\.([^}]+)\}")
BATCHES = ("/composite", "/composite/graph", "/composite/sobjects")


def is_batch(request: httpx.Request) -> bool:
    return request.method in {"POST", "PATCH"} and request.url.path.endswith(BATCHES)


async def run_batch(app: App, request: httpx.Request, fetch: Fetch) -> httpx.Response:
    sent = json_object(json.loads(request.content or b"{}")) or {}
    path = request.url.path
    if path.endswith("/composite/graph"):
        graphs: list[Json] = []
        for graph in json_objects(sent.get("graphs")):
            steps = json_objects(graph.get("compositeRequest"))
            results = await _steps(app, request, steps, fetch, all_or_none=True)
            graphs.append(
                {
                    "graphId": graph.get("graphId"),
                    "graphResponse": {"compositeResponse": results},
                    "isSuccessful": all(r["httpStatusCode"] < 400 for r in results),
                }
            )
        return answer(request, 200, {"graphs": graphs})
    if path.endswith("/composite"):
        steps = json_objects(sent.get("compositeRequest"))
        all_or_none = bool(sent.get("allOrNone"))
        results = await _steps(app, request, steps, fetch, all_or_none=all_or_none)
        return answer(request, 200, {"compositeResponse": results})
    return answer(request, 200, await _collection(app, request, sent, fetch))


async def _steps(
    app: App, request: httpx.Request, steps: list[Json], fetch: Fetch, *, all_or_none: bool
) -> list[Json]:
    answers: dict[str, Any] = {}
    results: list[Json] = []
    halted = False
    for step in steps:
        reference = str(step.get("referenceId") or "")
        if halted:
            body: Any = [{"errorCode": "PROCESSING_HALTED", "message": "An earlier step failed."}]
            results.append({"body": body, "httpStatusCode": 400, "referenceId": reference})
            continue
        url = _filled(str(step.get("url") or ""), answers)
        status, body = await _one(
            app,
            request,
            str(step.get("method") or "GET"),
            url,
            _filled(step.get("body"), answers),
            fetch,
        )
        answers[reference] = body
        results.append(
            {"body": body, "httpHeaders": {}, "httpStatusCode": status, "referenceId": reference}
        )
        halted = all_or_none and status >= 400
    return results


async def _collection(app: App, request: httpx.Request, sent: Json, fetch: Fetch) -> list[Json]:
    """sObject Collections: each record created (POST) or updated by its Id (PATCH)."""
    results: list[Json] = []
    for record in json_objects(sent.get("records")):
        kind = str((json_object(record.get("attributes")) or {}).get("type") or "")
        fields = {k: v for k, v in record.items() if k not in {"attributes", "Id"}}
        id = str(record.get("Id") or "")
        base = request.url.path.split("/composite/")[0]
        if request.method == "POST":
            status, body = await _one(
                app, request, "POST", f"{base}/sobjects/{kind}", fields, fetch
            )
            id = str((json_object(body) or {}).get("id") or "")
        else:
            url = f"{base}/sobjects/{kind}/{id}"
            status, body = await _one(app, request, "PATCH", url, fields, fetch)
        errors = json_objects(body) if status >= 400 else []
        results.append({"id": id or None, "success": status < 400, "errors": errors})
    return results


async def _one(
    app: App, request: httpx.Request, method: str, url: str, body: Any, fetch: Fetch
) -> tuple[int, Any]:
    whole = f"{request.url.scheme}://{request.url.host}{url}"
    step = (
        httpx.Request(method, whole, json=body)
        if body is not None
        else httpx.Request(method, whole)
    )
    response = await one_call(app, step, fetch)
    return response.status_code, response.json() if response.content else None


def _filled(value: Any, answers: dict[str, Any]) -> Any:
    """`value` with each `@{reference.field}` replaced by that field of the earlier answer."""
    if isinstance(value, str):
        whole = _REFERENCE.fullmatch(value)
        if whole:
            return _field(answers.get(whole.group(1)), whole.group(2))
        return _REFERENCE.sub(lambda m: str(_field(answers.get(m.group(1)), m.group(2))), value)
    if isinstance(value, dict):
        return {k: _filled(v, answers) for k, v in (json_object(value) or {}).items()}
    if isinstance(value, list):
        return [_filled(v, answers) for v in cast(list[Any], value)]
    return value


def _field(answer: Any, path: str) -> Any:
    found = answer
    for part in re.findall(r"[^.\[\]]+", path):
        if isinstance(found, list) and part.isdigit():
            items = cast(list[Any], found)
            found = items[int(part)] if int(part) < len(items) else None
        else:
            found = (json_object(found) or {}).get(part)
    return found
