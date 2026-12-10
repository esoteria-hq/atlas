"""Settings › Models › Decision over /ws: read, choose any provider/model, and remove saved keys."""

from atlas.api.contracts.decision import (
    DecisionChooseParams,
    DecisionGetParams,
    DecisionRemoveKeyParams,
    DecisionView,
)
from atlas.api.contracts.registry_types import MethodContract

DECISION_GET = MethodContract(
    "decision.get",
    DecisionGetParams,
    DecisionView,
    "Read the active ambient Decision model and all supported dedicated decision providers.",
)
DECISION_CHOOSE = MethodContract(
    "decision.choose",
    DecisionChooseParams,
    DecisionView,
    "Choose None (direct to language model), same as Language, or any dedicated decision provider.",
)
DECISION_REMOVE_KEY = MethodContract(
    "decision.remove_key",
    DecisionRemoveKeyParams,
    DecisionView,
    "Remove a saved API key for a dedicated decision provider.",
)

DECISION_METHODS = (DECISION_GET, DECISION_CHOOSE, DECISION_REMOVE_KEY)
