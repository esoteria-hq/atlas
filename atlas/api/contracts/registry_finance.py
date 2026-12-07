"""The user's money apps, read when they ask: the RPC descriptor of Finance's money picture."""

from atlas.api.contracts.finance_picture import FinancePicture, FinancePictureParams
from atlas.api.contracts.registry_types import MethodContract

FINANCE_PICTURE = MethodContract(
    "finance.picture",
    FinancePictureParams,
    FinancePicture,
    "Cash, what is owed to the user, what of it is overdue and what was spent this month, read"
    " now from each connected money app's reads (Stripe, QuickBooks, Xero). Each figure is one"
    " amount per currency, never added across currencies, with the apps it was read from. An app"
    " that doesn't answer leaves its figures out and is named under failed. Nothing is kept:"
    " Finance asks when it opens and when the user refreshes, never on a timer.",
)

FINANCE_METHODS = (FINANCE_PICTURE,)
