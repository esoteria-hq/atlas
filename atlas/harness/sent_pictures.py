"""The pictures each session's messages were sent with, kept in this process's memory and never
stored.

See docs/adr/2026-11-05-the-session-context-is-the-first-message.md."""

from collections import OrderedDict
from collections.abc import Mapping, Sequence

from atlas.pictures import Picture

BUDGET = 64 * 1024 * 1024

_kept: OrderedDict[str, dict[int, tuple[Picture, ...]]] = OrderedDict()


def remember(session_id: str, message_id: int, pictures: Sequence[Picture]) -> None:
    """Keep the `pictures` message `message_id` of `session_id` was sent with."""
    if not pictures:
        return
    if sum(len(picture.data) for picture in pictures) > BUDGET:
        return
    messages = _kept.setdefault(session_id, {})
    messages.pop(message_id, None)
    messages[message_id] = tuple(pictures)
    _kept.move_to_end(session_id)
    while _size() > BUDGET and len(_kept) > 1:
        _kept.popitem(last=False)
    while _size() > BUDGET and len(messages) > 1:
        del messages[next(iter(messages))]
    if _size() > BUDGET:
        _kept.clear()


def of(session_id: str) -> Mapping[int, Sequence[Picture]]:
    """Each of `session_id`'s messages kept with its pictures, by message id."""
    if session_id not in _kept:
        return {}
    _kept.move_to_end(session_id)
    return dict(_kept[session_id])


def withdraw(frame: Picture) -> None:
    """A privacy refusal must also exclude this exact frame from later presses."""
    for messages in _kept.values():
        for message_id, pictures in list(messages.items()):
            if any(picture is frame for picture in pictures):
                messages[message_id] = tuple(p for p in pictures if p is not frame)


def forget(session_id: str) -> None:
    _kept.pop(session_id, None)


def _size() -> int:
    return sum(
        len(picture.data)
        for messages in _kept.values()
        for pictures in messages.values()
        for picture in pictures
    )
