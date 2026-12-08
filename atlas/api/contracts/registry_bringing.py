"""Settings › What Atlas brings you: the RPC descriptors that read the page and change each part
of it."""

from atlas.api.contracts.bringing import (
    BringingCheckParams,
    BringingCorrectLessonParams,
    BringingPage,
    BringingReadParams,
    BringingRemoveLessonParams,
    BringingSetAutomatedAlertsParams,
    BringingSetCardValuationParams,
    BringingSetDecisionParams,
    BringingSetLevelParams,
    BringingSetWebhooksParams,
    BringingSetWritingFirstParams,
    BringingUndoParams,
)
from atlas.api.contracts.registry_types import MethodContract

BRINGING_READ = MethodContract(
    "bringing.read",
    BringingReadParams,
    BringingPage,
    "The whole page: the level, the hours and the number a day (the user's or the default),"
    " the standing checks, the Preferences, what Atlas noticed with each line's record, and this"
    " week's number and changes to what Atlas noticed.",
)
BRINGING_SET_LEVEL = MethodContract(
    "bringing.set_level",
    BringingSetLevelParams,
    BringingPage,
    "Set how much Atlas brings the user: Quiet, Balanced or Eager.",
)
BRINGING_SET_CARD_VALUATION = MethodContract(
    "bringing.set_card_valuation",
    BringingSetCardValuationParams,
    BringingPage,
    "Switch background dollar valuation on cards on or off.",
)
BRINGING_SET_AUTOMATED_ALERTS = MethodContract(
    "bringing.set_automated_alerts",
    BringingSetAutomatedAlertsParams,
    BringingPage,
    "Switch waking on automated problem alerts (CI, monitoring, security) on or off.",
)
BRINGING_SET_WRITING_FIRST = MethodContract(
    "bringing.set_writing_first",
    BringingSetWritingFirstParams,
    BringingPage,
    "Set the hours Atlas may write to the user first and the most notifications a day, as"
    " SetWritingFirst saves them; hours that start and end together are refused.",
)
BRINGING_ADD_CHECK = MethodContract(
    "bringing.add_check",
    BringingCheckParams,
    BringingPage,
    "Add a standing check in the user's words, as UpdateStandingChecks adds one; with an area, "
    "it is that area's Tune and replaces the area's check.",
)
BRINGING_REMOVE_CHECK = MethodContract(
    "bringing.remove_check",
    BringingCheckParams,
    BringingPage,
    "Take out the standing check saying these words, the area's with an area.",
)
BRINGING_REMOVE_LESSON = MethodContract(
    "bringing.remove_lesson",
    BringingRemoveLessonParams,
    BringingPage,
    "Take a line out of what Atlas noticed; the weekly review learns it again only from later"
    " cards.",
)
BRINGING_CORRECT_LESSON = MethodContract(
    "bringing.correct_lesson",
    BringingCorrectLessonParams,
    BringingPage,
    "Give a line of what Atlas noticed the user's words, read back from the second person it"
    " was shown in; its record stays.",
)
BRINGING_UNDO = MethodContract(
    "bringing.undo",
    BringingUndoParams,
    BringingPage,
    "Undo one of this week's changes to what Atlas noticed: a line put back where it stood, an"
    " update's earlier words, an add taken out.",
)
BRINGING_SET_DECISION = MethodContract(
    "bringing.set_decision",
    BringingSetDecisionParams,
    BringingPage,
    "Choose which ambient decision classifier filters app changes: auto, typesafe, llm, or off.",
)
BRINGING_SET_WEBHOOKS = MethodContract(
    "bringing.set_webhooks",
    BringingSetWebhooksParams,
    BringingPage,
    "Save self-hosted real-time webhook routing settings; seals any relay token with the Vault"
    " key.",
)

BRINGING_METHODS = (
    BRINGING_READ,
    BRINGING_SET_LEVEL,
    BRINGING_SET_CARD_VALUATION,
    BRINGING_SET_AUTOMATED_ALERTS,
    BRINGING_SET_WRITING_FIRST,
    BRINGING_ADD_CHECK,
    BRINGING_REMOVE_CHECK,
    BRINGING_REMOVE_LESSON,
    BRINGING_CORRECT_LESSON,
    BRINGING_UNDO,
    BRINGING_SET_DECISION,
    BRINGING_SET_WEBHOOKS,
)
