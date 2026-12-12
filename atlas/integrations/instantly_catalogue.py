"""Instantly's shipped catalogue of API v2 methods (`catalogues/instantly.json`, built by
`scripts/build_instantly_catalogue.py` from Instantly's published API description), with which
only read (the scopes Instantly's description gives each method say so), and what Atlas never
does: deleting anything, Instantly's API keys, and changing sending accounts or their warm-up."""

import functools
import json
from pathlib import Path
from typing import Any

from atlas.integrations.api_catalogue import Method
from atlas.integrations.instantly import BASE, NAME
from atlas.sales_policy import DENIED, operation_runs

type Json = dict[str, Any]

_CATALOGUE = Path(__file__).resolve().parent / "catalogues" / "instantly.json"

DELETE_REFUSAL = "Atlas never deletes anything in Instantly. The user can do it in Instantly."
KEY_REFUSAL = (
    "Atlas never reads or makes Instantly's API keys. The user manages them in Instantly's"
    " settings."
)
ACCOUNT_REFUSAL = (
    "Atlas never changes sending accounts or their warm-up. The user can do it in Instantly."
)


@functools.cache
def methods() -> dict[str, Method]:
    catalogue: Json = json.loads(_CATALOGUE.read_text(encoding="utf-8"))
    found: dict[str, Method] = {}
    for entry in catalogue["operations"]:
        found[entry["id"]] = Method(
            id=entry["id"],
            http_method=entry["method"],
            url=BASE + entry["path"],
            about=entry["about"],
            parameters=entry["parameters"],
            body=entry.get("body"),
            product=NAME,
            hints=entry.get("hints", ""),
            reads=entry["reads"],
            refused=refusal(entry["method"], entry["path"], reads=entry["reads"]),
            family=entry["family"],
        )
    return found


def refusal(http_method: str, path: str, *, reads: bool) -> str | None:
    """Why Atlas never calls `http_method` `path` (under API v2, such as "/campaigns/{id}"), or
    None."""
    if http_method == "DELETE" or "delete" in path.lower():
        return DELETE_REFUSAL
    if path.startswith("/api-keys"):
        return KEY_REFUSAL
    if path.startswith("/accounts") and not reads:
        return ACCOUNT_REFUSAL
    if operation_runs("instantly", "", method=http_method, path="/api/v2" + path) == "never":
        return DENIED
    return None
