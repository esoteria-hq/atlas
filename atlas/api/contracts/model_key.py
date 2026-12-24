"""The user's own model key on the wire: Settings › Language's methods (model_key.get, .models,
.save, .test, .remove), and the user's choice to run their chats on their own Claude or ChatGPT
subscription instead (.use_subscription, .leave_subscription), and whether the program each
subscription runs through is on the engine's computer and which account it is signed in to
(.programs). The key, and a sign-in token from `claude setup-token`, cross the wire only into the
engine, on the user's own save; no answer ever holds either
(docs/adr/2026-11-25-a-user-can-run-atlas-on-their-own-model-key.md,
docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md,
docs/adr/2026-12-07-atlas-names-the-account-its-plan-runs-on.md)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from atlas.api.contracts.request_keys import Keyed

type ModelProviderName = Literal[
    "openai", "anthropic", "openrouter", "deepseek", "kimi", "gemini", "model-server"
]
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
type BackgroundModelMode = Literal["inherit", "subscription", "provider"]
type SubagentModelMode = Literal["subscription", "provider"]
type ReasoningEffort = Literal["low", "medium", "high", "xhigh", "max", "ultra"]
type ModelPlan = Literal["atlas-key", "own-key"]
# The program a subscription runs through on the engine's computer: not installed, installed but
# not signed in to the plan (a key's sign-in counts as not), or signed in to it.
type ProgramState = Literal["missing", "signed-out", "signed-in"]
# Where a plan's program signs in from: its own folder, the login the user's terminal uses too, or
# Atlas's own folder for it, an account for Atlas alone.
type SignInFolder = Literal["program", "atlas"]
# How the chosen plan's program signs in: from a folder, or for Claude with a pasted token.
type SignIn = Literal["program", "atlas", "token"]
type SubscriptionRole = Literal["primary", "backup"]


class ModelProviderView(BaseModel):
    """A provider the user can bring a key to: the models offered, the first the default, where
    its keys are made (None: the user's own model server, which takes a key only if it asks for
    one), and what its free tier gives and asks when the models offered are free on it (None:
    they aren't)."""

    model_config = ConfigDict(extra="forbid")

    name: ModelProviderName
    shown: str
    models: list[str]
    keys_page: str | None
    free_tier: str | None


class ModelChoiceView(BaseModel):
    """A model the user can choose: its name as the provider takes it, the provider's own name for
    it when it gives one, whether it is the one Atlas recommends, and the reasoning effort levels
    it supports when the provider or subscription declares them."""

    model_config = ConfigDict(extra="forbid")

    name: str
    shown: str | None
    recommended: bool
    efforts: list[ReasoningEffort] | None = None


class ModelListView(BaseModel):
    """The models to choose from for one provider: with `listed`, the ones it serves to the key
    that are chat models calling tools, newest first; without, Atlas's suggestions, as when there
    is no key yet or the provider can't be asked. The user may still type any other name."""

    model_config = ConfigDict(extra="forbid")

    models: list[ModelChoiceView]
    listed: bool


class SubscriptionView(BaseModel):
    """The user's chats run on their `name` subscription: since when it was chosen in Settings
    (None when only the profile's config.yaml chooses it, which Settings can't undo), how its
    program signs in (its own sign-in, the one it keeps for Atlas alone, or for Claude a pasted
    token from `claude setup-token`), and for ChatGPT what the user reads when their Codex isn't
    the version Atlas was proven with. Never the token."""

    model_config = ConfigDict(extra="forbid")

    name: SubscriptionName
    since: float | None
    sign_in: SignIn
    in_config: bool
    note: str | None
    model: str | None = None


class BackgroundInheritView(BaseModel):
    """Background runs inherit the active primary model."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["inherit"] = "inherit"
    effort: ReasoningEffort = "medium"
    saved_at: float | None = None


class BackgroundSubscriptionView(BaseModel):
    """Background runs use a dedicated model on the active Claude or ChatGPT subscription."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["subscription"] = "subscription"
    subscription: SubscriptionName
    model: str
    saved_at: float
    effort: ReasoningEffort = "medium"


class BackgroundProviderView(BaseModel):
    """Background runs use a dedicated API provider or local model server. Never the key."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["provider"] = "provider"
    provider: ModelProviderName
    model: str
    saved_at: float
    refused: str | None = None
    address: str | None = None
    notes: list[str] = Field(default_factory=list)
    effort: ReasoningEffort = "medium"


type BackgroundModelView = Annotated[
    BackgroundInheritView | BackgroundSubscriptionView | BackgroundProviderView,
    Field(discriminator="mode"),
]


class SubagentInheritView(BaseModel):
    """Subagents inherit the active primary model."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["inherit"] = "inherit"
    effort: ReasoningEffort = "medium"


class SubagentSubscriptionView(BaseModel):
    """Subagents run a dedicated model on the active Claude or ChatGPT subscription."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["subscription"] = "subscription"
    subscription: SubscriptionName
    model: str
    saved_at: float
    effort: ReasoningEffort = "medium"


class SubagentProviderView(BaseModel):
    """Subagents run on a dedicated API provider or local model server. Never the key."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["provider"] = "provider"
    provider: ModelProviderName
    model: str
    saved_at: float
    refused: str | None = None
    address: str | None = None
    notes: list[str] = Field(default_factory=list)
    effort: ReasoningEffort = "medium"


type SubagentModelView = Annotated[
    SubagentInheritView | SubagentSubscriptionView | SubagentProviderView,
    Field(discriminator="mode"),
]


# Each company that can get some of what Atlas reads: a model provider, or a service the engine
# holds a key for.
type RecipientName = Literal[
    "openai",
    "anthropic",
    "openrouter",
    "deepseek",
    "kimi",
    "gemini",
    "mistral",
    "xai",
    "bfl",
    "model-server",
    "typesafe",
    "deepgram",
    "tavily",
    "perplexity",
    "langfuse",
]
type GoogleDataRule = Literal["allowed", "confirm_opt_out", "blocked"]


class DataRecipient(BaseModel):
    """A company that can get some of what Atlas reads from a connected app under the settings
    and keys Atlas has now, and what it gets, in the user's words. Connect's notice names each
    before a sign-in opens."""

    model_config = ConfigDict(extra="forbid")

    name: RecipientName
    shown: str
    gets: str
    runs_atlas: bool = Field(description="The AI Atlas runs on, which gets everything it reads.")
    google_data: GoogleDataRule = Field(
        default="allowed",
        description="Whether Google Workspace data can go to this company under current settings.",
    )
    opt_out_url: str | None = Field(
        default=None,
        description="Privacy settings page where a subscription user turns off model training.",
    )


class SubscriptionFallbackView(BaseModel):
    """Primary subscription is cooling down at its usage limit while the backup $0 subscription
    serves turns automatically."""

    model_config = ConfigDict(extra="forbid")

    primary: SubscriptionName
    active: SubscriptionName
    resets_at: float | None = None


class PaidFallbackView(BaseModel):
    """Explicit user consent to use the saved paid API key while every connected $0 subscription
    is at its usage limit, automatically expiring at `approved_until`."""

    model_config = ConfigDict(extra="forbid")

    approved_until: float
    provider: ModelProviderName
    model: str


# What Atlas does when the plan its work runs on is used up (`config_supplies.AtPlanLimit`).
type AtPlanLimit = Literal["switch", "wait", "ask"]


class SubscriptionWaterfallView(BaseModel):
    """Backup subscription, active $0 failover notice, and explicit paid API-key fallback state."""

    model_config = ConfigDict(extra="forbid")

    backup: SubscriptionView | None = None
    active_fallback: SubscriptionFallbackView | None = None
    paid_fallback: PaidFallbackView | None = None
    limited_until: float | None = None
    at_limit: AtPlanLimit = "switch"


class ModelKeyView(BaseModel):
    """Settings › Language: whose key calls go out on, the Plan the gateway named (None with no
    gateway), the saved key's provider and model, when it was saved, and when the provider
    refused it, in the user's words; for the user's own model server, the address its check
    kept and what Atlas can't do on the model or should warn of, in the user's words. Never the
    key."""

    model_config = ConfigDict(extra="forbid")

    use: ModelUse
    plan: ModelPlan | None
    provider: ModelProviderName | None
    model: str | None
    saved_at: float | None
    refused: str | None
    address: str | None
    notes: list[str]
    providers: list[ModelProviderView]
    subscription: SubscriptionView | None
    waterfall: SubscriptionWaterfallView = Field(default_factory=SubscriptionWaterfallView)
    background: BackgroundModelView = Field(default_factory=BackgroundInheritView)
    subagent: SubagentModelView = Field(default_factory=SubagentInheritView)
    effort: ReasoningEffort = "high"
    recipients: list[DataRecipient] = Field(
        description="Every company that can get what Atlas reads, the AI it runs on first; none"
        " runs Atlas while it has no AI."
    )


class ModelKeyGetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ModelKeyModelsParams(BaseModel):
    """The provider whose models to list, with the key the user typed; a null key lists them with
    the key saved for that provider, if any (a model server's only at the same address). For the
    user's own model server, its address. The key is used for this one read and never kept."""

    model_config = ConfigDict(extra="forbid")

    provider: ModelProviderName
    key: Annotated[SecretStr, Field(max_length=8192)] | None = None
    address: Annotated[str, Field(max_length=2048)] | None = None
    refresh: bool = False


class ModelKeySaveParams(Keyed):
    """The key the user typed, checked with its provider before it is kept, and the model tried
    with one small call that offers it a tool; for their own model server, its address and the
    key only when the server asks for one, the server checked before it is kept
    (`harness.model_server`). A null key keeps the one saved before, for a change of model alone:
    the same provider's, and a model server's only at the same address; it is checked again
    before the new model is kept (`store.model_keys.kept`).

    The engine trims the model, the key and the address and says plainly when one is the wrong
    size or shape (`store.model_keys.checked`, `model_providers.server_address`); these bounds
    only keep a request small."""

    model_config = ConfigDict(extra="forbid")

    provider: ModelProviderName
    model: Annotated[str, Field(min_length=1, max_length=4096)]
    key: Annotated[SecretStr, Field(max_length=8192)] | None = SecretStr("")
    address: Annotated[str, Field(max_length=2048)] | None = None
    keep_subscription: bool = False


class ModelKeySaveBackgroundParams(Keyed):
    """Save a dedicated model and/or reasoning effort for background runs: inherit the primary
    model with an explicit effort, run a dedicated model on the active Claude or ChatGPT
    subscription, or run on any API provider or local model server (reusing the saved primary or
    background key when `key` is null and the provider matches)."""

    model_config = ConfigDict(extra="forbid")

    mode: BackgroundModelMode = "provider"
    subscription: SubscriptionName | None = None
    provider: ModelProviderName | None = None
    model: Annotated[str, Field(min_length=1, max_length=4096)] | None = None
    key: Annotated[SecretStr, Field(max_length=8192)] | None = None
    address: Annotated[str, Field(max_length=2048)] | None = None
    effort: ReasoningEffort | None = None


class ModelKeySaveSubagentParams(Keyed):
    """Save a dedicated model for interactive subagents: on the active Claude or ChatGPT
    subscription (restricted to that subscription's own models) or on any API provider or local
    model server (reusing the saved primary or subagent key when `key` is null and the provider
    matches)."""

    model_config = ConfigDict(extra="forbid")

    mode: SubagentModelMode
    subscription: SubscriptionName | None = None
    provider: ModelProviderName | None = None
    model: Annotated[str, Field(min_length=1, max_length=4096)]
    key: Annotated[SecretStr, Field(max_length=8192)] | None = None
    address: Annotated[str, Field(max_length=2048)] | None = None
    effort: ReasoningEffort | None = None


class ModelKeyTestParams(BaseModel):
    """The provider whose key to ask about: the key the user typed, used for this one read and
    never kept, else the one saved for it. For the user's own model server, the saved one at its
    address, with its model."""

    model_config = ConfigDict(extra="forbid")

    provider: ModelProviderName
    key: Annotated[SecretStr, Field(max_length=8192)] | None = None


class ModelKeyTestView(BaseModel):
    """What the provider, or the user's own model server, said of the key: whether it works, in a
    sentence for the user. Never the key."""

    model_config = ConfigDict(extra="forbid")

    works: bool
    said: str


class ModelKeyRemoveParams(Keyed):
    model_config = ConfigDict(extra="forbid")


class ModelKeyUseSubscriptionParams(Keyed):
    """Run the user's chats on their `name` subscription once it is checked: Claude once their own
    Claude Code answers one small turn signed in, ChatGPT once their own Codex says it is signed in
    with ChatGPT. `token`, from `claude setup-token`, signs Claude in where nobody can run `claude`
    (a server); ChatGPT takes none. `sign_in` names the folder the program signs in from: its own,
    the login the user's terminal uses too, or Atlas's own, which the program's own sign-in filled
    for an account for Atlas alone (`paths.plan_sign_in_dir`); never with a token. With neither,
    the subscription signs in as it did before, else from the program's own folder."""

    model_config = ConfigDict(extra="forbid")

    name: SubscriptionName
    token: Annotated[SecretStr, Field(min_length=1, max_length=8192)] | None = None
    sign_in: SignInFolder | None = None
    model: Annotated[str, Field(max_length=200)] | None = None
    role: SubscriptionRole = "primary"


class ModelKeyLeaveSubscriptionParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    name: SubscriptionName | None = None


class ModelKeySwapSubscriptionsParams(Keyed):
    """Swap the primary and backup subscriptions so the backup becomes primary."""

    model_config = ConfigDict(extra="forbid")


class ModelKeyApprovePaidFallbackParams(Keyed):
    """Explicitly allow Atlas to use the saved paid API key while connected $0 subscriptions are
    at their usage limits, automatically expiring once a subscription resets. `task_id`: the turn
    the user pressed it for, the one chat waiting on a limit that goes on now; with none, all do."""

    model_config = ConfigDict(extra="forbid")

    task_id: str | None = None


class ModelKeyRevokePaidFallbackParams(Keyed):
    """Stop using the saved paid API key as a fallback for limited subscriptions."""

    model_config = ConfigDict(extra="forbid")


class ModelKeySetAtLimitParams(Keyed):
    """What Atlas does when the plan its work runs on is used up: another connected plan answers
    (`switch`), the work waits for the reset (`wait`), or it waits for the user to say (`ask`)."""

    model_config = ConfigDict(extra="forbid")

    at_limit: AtPlanLimit


class ModelKeySetEffortParams(Keyed):
    """Set the reasoning effort used for interactive chats across subscriptions, API keys, and
    local servers."""

    model_config = ConfigDict(extra="forbid")

    effort: ReasoningEffort


class ModelKeyProgramsParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh: bool = False


class PlanAccountView(BaseModel):
    """Who a plan's program says it is signed in as: the account's email and the plan, in the
    user's words ("Claude Max 20x", "ChatGPT Plus"), each None when the program doesn't say, as a
    pasted Claude token names neither. Never a token."""

    model_config = ConfigDict(extra="forbid")

    email: str | None
    plan: str | None


def _no_choices() -> list[ModelChoiceView]:
    return []


class SubscriptionProgramView(BaseModel):
    """A subscription's program on the engine's computer, as the program itself says: whether it
    is installed and signed in, and as whom, from its own sign-in (`account`, or the pasted token
    when the subscription signs in with one) and from the one it keeps for Atlas alone (`atlas`,
    None until the user signs in to one); and the commands the user runs there: the one that
    installs it, and the one that signs it in with no browser on that computer."""

    model_config = ConfigDict(extra="forbid")

    state: ProgramState
    account: PlanAccountView | None
    atlas: PlanAccountView | None
    install: str
    sign_in: str
    models: list[str] = Field(default_factory=list)
    model_choices: list[ModelChoiceView] = Field(default_factory=_no_choices)
    models_listed: bool = False
    version: str | None = None
    latest_version: str | None = None
    update: str | None = None


class ModelKeyProgramsView(BaseModel):
    """Claude Code, for the Claude subscription, and Codex, for ChatGPT's."""

    model_config = ConfigDict(extra="forbid")

    claude: SubscriptionProgramView
    chatgpt: SubscriptionProgramView


class LocalModelServerView(BaseModel):
    """A local model server detected on the engine's loopback interface (Ollama or LM Studio)."""

    model_config = ConfigDict(extra="forbid")

    name: str
    address: str
    models: list[str]
    needs_key: bool


class ModelKeyLocalServersParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ModelKeyLocalServersView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    servers: list[LocalModelServerView]
