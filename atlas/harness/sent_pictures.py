"""The pictures each session's messages were sent with, kept in this process's memory and never
stored, so a later run of the session sends each message with its pictures as its first run did
and the model API's prompt cache still serves it, as Grok Bot keeps a picture in its history
(docs/adr/2026-11-05-the-session-context-is-the-first-message.md). A restart, or the sessions
used least recently past `BUDGET`, forget theirs: their messages then go with words alone."""

from collections import OrderedDict
from collections.abc import Mapping, Sequence

from atlas.pictures import Picture

# The base64 every session's kept pictures may take together: about a hundred of Compose's
# window pictures.
BUDGET = 64 * 1024 * 1024

_kept: OrderedDict[str, dict[int, tuple[Picture, ...]]] = OrderedDict()


def remember(session_id: str, message_id: int, pictures: Sequence[Picture]) -> None:
    """Keep the `pictures` message `message_id` of `session_id` was sent with."""
    if not pictures:
        return
    _kept.setdefault(session_id, {})[message_id] = tuple(pictures)
    _kept.move_to_end(session_id)
    while _size() > BUDGET and len(_kept) > 1:
        _kept.popitem(last=False)
    if _size() > BUDGET:
        _kept.clear()


def of(session_id: str) -> Mapping[int, Sequence[Picture]]:
    """Each of `session_id`'s messages kept with its pictures, by message id."""
    if session_id not in _kept:
        return {}
    _kept.move_to_end(session_id)
    return dict(_kept[session_id])


def forget(session_id: str) -> None:
    _kept.pop(session_id, None)


def _size() -> int:
    return sum(
        len(picture.data)
        for messages in _kept.values()
        for pictures in messages.values()
        for picture in pictures
    )
