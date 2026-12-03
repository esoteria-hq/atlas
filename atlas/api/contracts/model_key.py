"""The user's own model key on the wire: Settings › Model's methods (model_key.get, .save,
.remove), and the user's choice to run their chats on their own Claude or ChatGPT subscription
instead (.use_subscription, .leave_subscription). The key, and a sign-in token from
`claude setup-token`, cross the wire only into the engine, on the user's own save; no answer ever
holds either
(docs/adr/2026-11-25-a-user-can-run-atlas-on-their-own-model-key.md,
docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from atlas.api.contracts.request_keys import Keyed

type ModelProviderName = Literal["openai", "anthropic", "openrouter", "deepseek", "kimi", "gemini"]
# Whose key the profile's model calls go out on, or why none can: no key saved on the own-key
# Plan, or the saved one refused there; or the user's chats run on a subscription of theirs.
type ModelUse = Literal[
    "atlas-key",
    "own-key",
    "needs-key",
    "key-refused",
    "claude-subscription",
    "chatgpt-subscription",
]
# The user's own subscriptions a chat can run on: Claude through Claude Code, ChatGPT through Codex.
type SubscriptionName = Literal["claude", "chatgpt"]
type ModelPlan = Literal["atlas-key", "own-key"]


class ModelProviderView(BaseModel):
    """A provider the user can bring a key to: the models offered, the first the default, where
    its keys are made, and what its free tier gives and asks when the models offered are free on
    it (None: they aren't)."""

    model_config = ConfigDict(extra="forbid")

    name: ModelProviderName
    shown: str
    models: list[str]
    keys_page: str
    free_tier: str | None


class SubscriptionView(BaseModel):
    """The user's chats run on their `name` subscription: since when it was chosen in Settings
    (None when only the profile's config.yaml chooses it, which Settings can't undo), whether a
    pasted token from `claude setup-token` signs Claude in, and for ChatGPT what the user reads
    when their Codex isn't the version Atlas was proven with. Never the token."""

    model_config = ConfigDict(extra="forbid")

    name: SubscriptionName
    since: float | None
    token: bool
    in_config: bool
    note: str | None


class ModelKeyView(BaseModel):
    """Settings › Model: whose key calls go out on, the Plan the gateway named (None with no
    gateway), the saved key's provider and model, when it was saved, and when the provider
    refused it, in the user's words. Never the key."""

    model_config = ConfigDict(extra="forbid")

    use: ModelUse
    plan: ModelPlan | None
    provider: ModelProviderName | None
    model: str | None
    saved_at: float | None
    refused: str | None
    providers: list[ModelProviderView]
    subscription: SubscriptionView | None


class ModelKeyGetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ModelKeySaveParams(Keyed):
    """The key the user typed, checked with its provider before it is kept.

    The engine trims the model and the key and says plainly when either is the wrong size
    (`store.model_keys.checked`); these bounds only keep a request small."""

    model_config = ConfigDict(extra="forbid")

    provider: ModelProviderName
    model: Annotated[str, Field(min_length=1, max_length=4096)]
    key: Annotated[SecretStr, Field(min_length=1, max_length=8192)]


class ModelKeyRemoveParams(Keyed):
    model_config = ConfigDict(extra="forbid")


class ModelKeyUseSubscriptionParams(Keyed):
    """Run the user's chats on their `name` subscription once it is checked: Claude once their own
    Claude Code answers one small turn signed in, ChatGPT once their own Codex says it is signed in
    with ChatGPT. `token`, from `claude setup-token`, signs Claude in where nobody can run `claude`
    (a server); None keeps the token pasted before, or Claude Code's own sign-in. ChatGPT takes
    none."""

    model_config = ConfigDict(extra="forbid")

    name: SubscriptionName
    token: Annotated[SecretStr, Field(min_length=1, max_length=8192)] | None = None


class ModelKeyLeaveSubscriptionParams(Keyed):
    model_config = ConfigDict(extra="forbid")
