"""Settings → Auto-review's numbers over /ws (ws.HANDLERS takes them from
AUTO_REVIEW_NUMBERS_ANSWERS): Auto Review's last 30 days, as `store.auto_review_numbers` counts
them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api.contracts.auto_review_numbers import AutoReviewNumbersParams, AutoReviewNumbersView
from atlas.api.method_answers import rpc
from atlas.store import auto_review_numbers

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

DAYS = 30
_DAY = 86_400


async def numbers(connection: RpcConnection, _: AutoReviewNumbersParams) -> AutoReviewNumbersView:
    start = connection.accounts.clock().timestamp() - DAYS * _DAY
    counted = auto_review_numbers.since(connection.database, start)
    return AutoReviewNumbersView(
        days=DAYS,
        checked=counted.checked,
        allowed=counted.allowed,
        stopped=counted.stopped,
        then_allowed=counted.then_allowed,
        then_denied=counted.then_denied,
        waiting=counted.waiting,
    )


AUTO_REVIEW_NUMBERS_ANSWERS = (
    rpc(
        "auto_review.numbers",
        numbers,
        (
            "Auto Review's last 30 days: the actions it checked, let go and stopped, and of"
            " those stopped how many the user then allowed, turned down or still has waiting on"
            " a card."
        ),
    ),
)
