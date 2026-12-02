"""Tell us: what the user tells Esoteria from the app or the website."""

from atlas.api.contracts.feedback import FeedbackSendParams, FeedbackSendResult
from atlas.api.contracts.registry_types import MethodContract

FEEDBACK_SEND = MethodContract(
    "feedback.send",
    FeedbackSendParams,
    FeedbackSendResult,
    "Keep a few words the user wrote in Tell us, for Esoteria; refused when only spaces.",
)

FEEDBACK_METHODS = (FEEDBACK_SEND,)
