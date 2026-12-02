"""The card stamp on an Outlook email or event Atlas makes: a single-value extended property,
which Graph keeps on the item once it is sent and can filter by
(learn.microsoft.com/en-us/graph/api/singlevaluelegacyextendedproperty-get). Graph documents no
way to choose an email's internetMessageId, so the property is what an Outlook send is found by."""

from typing import Any

type Json = dict[str, Any]

# A named MAPI property in a property set of Atlas's own (a GUID made for it), holding a card's
# id. Its name is neutral, so a copy of the item that keeps its properties (within the user's
# organization) says nothing about how it was sent
# (docs/adr/2026-10-26-a-card-stamps-what-it-sends-and-atlas-looks-before-asking.md).
STAMP_PROPERTY = "String {6f0c2a51-8d1e-4b7a-9c3f-2e5d8a17b4c6} Name Ref"


def stamped(stamp: str) -> list[Json]:
    """The item's `singleValueExtendedProperties`, carrying `stamp`."""
    return [{"id": STAMP_PROPERTY, "value": stamp}]


def carrying(stamp: str) -> str:
    """The `$filter` that finds the items carrying `stamp`."""
    quoted = stamp.replace("'", "''")
    return (
        f"singleValueExtendedProperties/Any(ep: ep/id eq '{STAMP_PROPERTY}'"
        f" and ep/value eq '{quoted}')"
    )
