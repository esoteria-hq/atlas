"""The Atlas balance's RPC descriptor: Settings → Account's read of it."""

from atlas.api.contracts.atlas_balance import AtlasBalance, BalanceReadParams
from atlas.api.contracts.costs import CostReadParams, CostReadResult
from atlas.api.contracts.registry_types import MethodContract

BALANCE_READ = MethodContract(
    "balance.read",
    BalanceReadParams,
    AtlasBalance,
    "The user's Atlas balance: what is available for Atlas-supplied sales work, what open"
    " holds set aside, and every entry (the testing grant, and each Sales quote's hold,"
    " charges and release), the newest written first, in millionths of a dollar.",
)
COST_READ = MethodContract(
    "cost.read",
    CostReadParams,
    CostReadResult,
    "Read billed model usage, estimates, and pending reservations separately.",
)

BALANCE_METHODS = (
    BALANCE_READ,
    COST_READ,
)
