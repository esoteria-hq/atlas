"""Single-value extended properties as the fake Graph keeps them on a message or event, and the
one `$filter` on them it reads: `singleValueExtendedProperties/Any(ep: ep/id eq '<id>' and
ep/value eq '<value>')`
(learn.microsoft.com/en-us/graph/api/singlevaluelegacyextendedproperty-get)."""

import re
from typing import Any

type Json = dict[str, Any]

_FILTER = re.compile(
    r"singleValueExtendedProperties/Any\(ep: ep/id eq '((?:[^']|'')*)'"
    r" and ep/value eq '((?:[^']|'')*)'\)"
)


def properties_of(body: Json) -> dict[str, str]:
    """The properties a create or update request's body sets, by id."""
    given: list[Json] = body.get("singleValueExtendedProperties") or []
    return {str(each["id"]): str(each["value"]) for each in given}


def wanted(filter_: str) -> tuple[str, str] | None:
    """The property id and value the `$filter` asks for; None for any other filter."""
    found = _FILTER.fullmatch(filter_)
    if found is None:
        return None
    return found[1].replace("''", "'"), found[2].replace("''", "'")
