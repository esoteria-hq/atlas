"""A card's files (an email's attachments, a Slack message's or a text's files), each kept in its
payload as file sources pinned it, and the rep's edit that takes some off (`files`): the positions
of the stored files that stay, in the card's order. Nothing else is taken: never a new file, a
reorder, a file twice or a changed file, so what goes is exactly what the card showed. With none
left the send is its words alone."""

from typing import cast

from atlas.card_kinds import CardKind, facts
from atlas.store.approvals import JsonObject


class Refused(ValueError):
    """The edit names files the card doesn't hold as asked; the message says why, for the rep."""


def carried(kind: CardKind, payload: JsonObject) -> list[JsonObject]:
    """The files a card of `kind` carries, in the order its card shows them; none for a kind
    that sends no files."""
    key = facts(kind).files_field
    return list(cast(list[JsonObject], payload.get(key) or [])) if key else []


def kept(
    kind: CardKind, proposed: JsonObject, payload: JsonObject, positions: object
) -> JsonObject:
    """`payload` (the card's, with the rep's other edits) carrying only the files `proposed` (the
    card as it waits) holds at `positions`, in that order. Raises Refused for anything but
    positions of its files, each once, in the card's order. A kind that sends no files raises
    KeyError: its edits never hold `files` (`KindFacts.editable`)."""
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
    """The positions as given; Refused for anything but a list of whole numbers."""
    if isinstance(positions, list):
        given = cast(list[object], positions)
        if all(type(each) is int for each in given):
            return cast(list[int], given)
    raise Refused("Say which files stay by their places on the card.")
