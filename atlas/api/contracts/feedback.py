"""Tell us (`feedback.send`): a few words the user writes to Esoteria from the app or the website,
kept in the profile for the builder to carry to the Accounts Slack channel
(docs/adr/2026-11-25-a-guests-feedback-reaches-the-developer-through-the-builder.md)."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

MAX_WORDS = 2_000


class FeedbackSendParams(Keyed):
    words: str = Field(min_length=1, max_length=MAX_WORDS)


class FeedbackSendResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kept: bool
