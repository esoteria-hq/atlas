"""Model setup cards on the wire: in a chat, Atlas offers to configure an image, video or audio
model the request needs, with inline key entry, 1-click key reuse when a compatible provider key
is already saved, or a link to Settings › Models, and Not now."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from atlas.api.contracts.request_keys import Keyed
from atlas.provider_keys import KeyFrom

type ModelCapability = Literal["image", "video", "audio"]
type ModelSetupCardState = Literal["waiting", "configured", "not_now"]


def _no_providers() -> list["ModelSetupProvider"]:
    return []


class ModelSetupProvider(BaseModel):
    """One cloud provider that can satisfy a model setup card."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(description='Provider id such as "openai", "gemini" or "fal".')
    name: str = Field(description='Display name such as "Google", "OpenAI" or "fal".')
    model: str = Field(
        description="Default model id that becomes active when this provider is used."
    )
    keys_at: str = Field(description="URL where the user gets an API key for this provider.")
    key_from: KeyFrom | None = Field(
        default=None,
        description=(
            "Where an already-available key for this provider lives; null when no key is set."
        ),
    )


class ModelSetupCard(BaseModel):
    """A chat card asking the user to configure an image, video or audio model."""

    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str
    tool_call_id: str = Field(
        description="The tool call that put up this card, so it sits under that reply."
    )
    capability: ModelCapability = Field(description="Which model slot the request needs.")
    name: str = Field(description='Human label such as "Image model" or "Video model".')
    why: str = Field(
        description='Atlas\'s words for what it needs the model for: "to generate your picture".'
    )
    state: ModelSetupCardState
    asked_at: float
    configured_label: str = Field(
        default="",
        description='Once configured, the active provider and model ("Google · Imagen 3").',
    )
    reusable_provider: ModelSetupProvider | None = Field(
        default=None,
        description=(
            "A compatible provider that already has a saved or environment API key while the card "
            "waits, enabling one-click activation without pasting a key."
        ),
    )
    providers: list[ModelSetupProvider] = Field(
        default_factory=_no_providers,
        description="Cloud providers the card offers for inline key setup while it waits.",
    )


class ModelSetupCardPayload(BaseModel):
    """The `model_setup.card` event payload: a Model setup card asked or settled."""

    model_config = ConfigDict(extra="forbid")

    card: ModelSetupCard


class ModelSetupCardListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1)


class ModelSetupCardListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cards: list[ModelSetupCard]


class ModelSetupCardNotNowParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    card_id: str = Field(min_length=1)


class ModelSetupCardNotNowResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    card: ModelSetupCard


class ModelSetupCardSaveKeyParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    card_id: str = Field(min_length=1)
    provider: str = Field(min_length=1, description="Provider id chosen in the card.")
    key: SecretStr | None = Field(
        default=None,
        description=(
            "API key pasted in the card; omit or pass null to activate an already-saved key "
            "for one-click reuse."
        ),
    )


class ModelSetupCardSaveKeyResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    card: ModelSetupCard
    refused: str | None = Field(
        default=None,
        description="The provider's refusal when the key failed verification; null when saved.",
    )
