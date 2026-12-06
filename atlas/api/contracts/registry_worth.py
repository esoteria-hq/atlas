"""What Atlas's work is worth: the RPC descriptors of the month at a glance and of the user's own
figure for a card."""

from atlas.api.contracts.approvals import ApprovalValueParams, ApprovalValueResult
from atlas.api.contracts.financial import FinancialSummary, FinancialSummaryParams
from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.worth import WorthTallyParams, WorthTallyResult

WORTH_TALLY = MethodContract(
    "worth.tally",
    WorthTallyParams,
    WorthTallyResult,
    "What the cards that went out in the user's month are worth, in Grow and Save and each"
    " currency on its own, each deal once; and how many times Atlas answered the user.",
)
APPROVAL_VALUE = MethodContract(
    "approval.value",
    ApprovalValueParams,
    ApprovalValueResult,
    "The user's own figure for a card, typed or spoken (\"it's worth 30k\"): it replaces"
    " Atlas's wherever the card's worth is read (the card, the month's tally, a routine's"
    ' worth), marked by "rep" and "You said". On a card with a deal it is that deal\'s'
    " amount, so the month still counts the deal once; on one without, it counts on its own."
    " A null amount forgets it and Atlas's figure is the card's again. Every client hears"
    " the card as approval.update. Refused (invalid params) for an unknown card and a"
    " payment.",
)
FINANCIAL_SUMMARY = MethodContract(
    "financial.summary",
    FinancialSummaryParams,
    FinancialSummary,
    "In play and realized financial benefits, each counted once in its own currency; with an"
    " area, only the benefits of that work area's cards and work.",
)

WORTH_METHODS = (
    WORTH_TALLY,
    APPROVAL_VALUE,
    FINANCIAL_SUMMARY,
)
