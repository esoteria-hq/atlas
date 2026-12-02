"""Settings → Auto-review's numbers over /ws (ws.HANDLERS takes them from
AUTO_REVIEW_NUMBERS_ANSWERS): Auto Review's last 30 days, as `store.auto_review_numbers` counts
them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api.contracts.auto_review_numbers import AutoReviewNumbersParams, AutoReviewNumbersView
from atlas.api.contracts.registry_auto_review_numbers import AUTO_REVIEW_NUMBERS
from atlas.api.method_answers import answered_by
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


AUTO_REVIEW_NUMBERS_ANSWERS = (answered_by(AUTO_REVIEW_NUMBERS, numbers),)
