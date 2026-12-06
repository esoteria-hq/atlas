"""A card's files (an email's attachments, a Slack message's or a text's files), and the user's
edit that takes some off (`files`)."""

from typing import cast

from atlas.card_kinds import CardKind, facts
from atlas.store.approvals import JsonObject


class Refused(ValueError):
    """The edit names files the card doesn't hold as asked; the message says why, for the user."""


def carried(kind: CardKind, payload: JsonObject) -> list[JsonObject]:
    key = facts(kind).files_field
    return list(cast(list[JsonObject], payload.get(key) or [])) if key else []


def kept(
    kind: CardKind, proposed: JsonObject, payload: JsonObject, positions: object
) -> JsonObject:
    """`payload` carrying only the files of `proposed` at `positions`, in that order. Raises
    Refused for anything but positions of its files, each once, in the card's order; KeyError for
    a kind that sends no files."""
    key = facts(kind).files_field
    if key is None:
        raise KeyError(kind)
    stored, places = carried(kind, proposed), _places(positions)
    if any(not 0 <= place < len(stored) for place in places):
        raise Refused("That file isn't on this card. Ask Atlas in the chat to add a file.")
    if places != sorted(set(places)):
        raise Refused("The files stay in the card's order, each once.")
    return {**payload, key: [stored[place] for place in places]}


def _places(positions: object) -> list[int]:
    if isinstance(positions, list):
        given = cast(list[object], positions)
        if all(type(each) is int for each in given):
            return cast(list[int], given)
    raise Refused("Say which files stay by their places on the card.")
