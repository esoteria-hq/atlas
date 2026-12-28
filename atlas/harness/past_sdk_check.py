"""How a Responses API call's history and tools reach the wire without the OpenAI SDK's check."""

from typing import Any

from openai import Omit


def past_sdk_check(body: dict[str, Any]) -> dict[str, Any]:
    """`body`, the arguments of `responses.create`, sending the same bytes for far less CPU.

    The SDK compares each item it is given with every item type it knows, looking for fields to
    rename: about half a millisecond an item, on the engine's event loop. Atlas writes the API's
    own names, so its items go in `extra_body`, which the SDK merges in unread. An empty list
    stays behind as each one's argument because it holds the field's place in the JSON."""
    unread = {
        key: body[key]
        for key in ("input", "tools")
        if key in body and not isinstance(body[key], Omit)
    }
    return {**body, **{key: [] for key in unread}, "extra_body": unread}
