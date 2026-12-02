"""Settings → Auto-review's numbers: the RPC descriptor."""

from atlas.api.contracts.auto_review_numbers import AutoReviewNumbersParams, AutoReviewNumbersView
from atlas.api.contracts.registry_types import MethodContract

AUTO_REVIEW_NUMBERS = MethodContract(
    "auto_review.numbers",
    AutoReviewNumbersParams,
    AutoReviewNumbersView,
    "Auto Review's last 30 days: the actions it checked, let go and stopped, and of those"
    " stopped how many the user then allowed, turned down or still has waiting on a card.",
)

AUTO_REVIEW_NUMBERS_METHODS = (AUTO_REVIEW_NUMBERS,)
