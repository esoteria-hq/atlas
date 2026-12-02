"""Ids from the model, made safe to put in a request's path: each one is a single path segment, so
an id like `../messages/x` can never reach another resource."""

from urllib.parse import quote

from atlas.integrations.errors import ProviderError


def segment(value: str) -> str:
    """`value` as one percent-encoded path segment. Raises ProviderError for an empty id, or
    one that is only dots."""
    if not value or value.strip(".") == "":
        raise ProviderError("not_found", f"{value!r} isn't an id.")
    return quote(value, safe="")
