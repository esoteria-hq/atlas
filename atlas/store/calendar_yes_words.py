"""A calendar card's yes word from its change: Book, Update, Cancel meeting, Decline (someone else's
meeting, or an invite answered no), Accept or Maybe. The card's key (`api/yes_words`) and the wake
after the user's decision (`harness/card_wakes`) say the same word."""

from collections.abc import Mapping

_ANSWER = {"accepted": "Accept", "declined": "Decline", "tentative": "Maybe"}
_CHANGE = {"create": "Book", "update": "Update", "cancel": "Cancel meeting"}


def calendar_yes_word(action: str, response: str | None, declines: bool) -> str:
    """What the yes on a calendar change does: `respond` says the answer, a `cancel` that
    `declines` someone else's meeting says Decline."""
    if action == "respond":
        return _ANSWER.get(response or "", "Reply")
    if action == "cancel" and declines:
        return "Decline"
    return _CHANGE[action]


def calendar_yes_word_of(payload: Mapping[str, object]) -> str:
    """`calendar_yes_word` read from a `calendar.change` card's payload."""
    response = payload.get("response")
    return calendar_yes_word(
        str(payload["action"]),
        response if isinstance(response, str) else None,
        payload.get("declines") is True,
    )
