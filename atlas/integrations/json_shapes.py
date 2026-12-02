"""The shapes in a provider's decoded JSON, read without trusting what the provider sent."""

from typing import Any, cast

import httpx


def json_object(value: object) -> dict[str, Any]:
    """`value` when the JSON gave an object there; empty for anything else."""
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}


def json_list(value: object) -> list[object]:
    """`value` when the JSON gave a list there; empty for anything else."""
    return cast(list[object], value) if isinstance(value, list) else []


def json_objects(value: object) -> list[dict[str, Any]]:
    """The objects in a list the JSON gave, skipping anything else; empty when it is no list."""
    return [cast(dict[str, Any], item) for item in json_list(value) if isinstance(item, dict)]


def decoded_json(response: httpx.Response) -> object:
    """The response's decoded JSON; None when its body is not JSON."""
    try:
        return response.json()
    except ValueError:
        return None


def data_answer(response: httpx.Response) -> dict[str, Any]:
    """The response's JSON object; any other JSON under `data`, and empty when it is not JSON."""
    try:
        body: object = response.json()
    except ValueError:
        return {}
    return cast(dict[str, Any], body) if isinstance(body, dict) else {"data": body}


def items_answer(response: httpx.Response) -> dict[str, Any]:
    """The response's JSON object; any other JSON under `items`, and empty when there is no body.

    A body that is not JSON raises, unlike `data_answer`."""
    if not response.content:
        return {}
    body: object = response.json()
    return cast(dict[str, Any], body) if isinstance(body, dict) else {"items": body}
