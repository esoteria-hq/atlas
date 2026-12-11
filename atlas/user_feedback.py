"""Something a user told Esoteria, as the profile says it and the Accounts store keeps it: shared
by the store (`store.guest_feedback`), the gateway (`gateway.feedback`) and the builder, which the
gateway's standalone rule keeps from sharing the store's own types."""

from dataclasses import dataclass
from typing import Literal

# Tell us; a guest's reply to Atlas's day 2 or day 6 ask; why a guest whose week ended didn't pay.
type FeedbackKind = Literal["tell-us", "day-2", "day-6", "week-ended"]


@dataclass(frozen=True)
class Said:
    """`key` is unique within its Account, so it is kept once however often it is read."""

    key: str
    kind: FeedbackKind
    words: str
    said_at: float
    diagnostics_id: str | None = None
