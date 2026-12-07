"""A calendar card's yes word from its change."""

from collections.abc import Mapping

_ANSWER = {"accepted": "Accept", "declined": "Decline", "tentative": "Maybe"}
_CHANGE = {"create": "Book", "update": "Update", "cancel": "Cancel meeting"}


def calendar_yes_word(action: str, response: str | None, declines: bool) -> str:
    if action == "respond":
        return _ANSWER.get(response or "", "Reply")
    if action == "cancel" and declines:
        return "Decline"
    return _CHANGE[action]


def calendar_yes_word_of(payload: Mapping[str, object]) -> str:
    response = payload.get("response")
    return calendar_yes_word(
        str(payload["action"]),
        response if isinstance(response, str) else None,
        payload.get("declines") is True,
    )
