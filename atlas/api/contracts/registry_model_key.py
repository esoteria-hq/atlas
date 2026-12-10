"""Settings › Language: the RPC descriptors that read, save and remove the user's own model key,
list the models it can run, and choose or leave a subscription of the user's (Claude or ChatGPT) for
their chats."""

from atlas.api.contracts.model_key import (
    ModelKeyGetParams,
    ModelKeyLeaveSubscriptionParams,
    ModelKeyLocalServersParams,
    ModelKeyLocalServersView,
    ModelKeyModelsParams,
    ModelKeyProgramsParams,
    ModelKeyProgramsView,
    ModelKeyRemoveParams,
    ModelKeySaveParams,
    ModelKeySaveSubagentParams,
    ModelKeySetEffortParams,
    ModelKeyTestParams,
    ModelKeyTestView,
    ModelKeyUseSubscriptionParams,
    ModelKeyView,
    ModelListView,
)
from atlas.api.contracts.registry_types import MethodContract

MODEL_KEY_GET = MethodContract(
    "model_key.get",
    ModelKeyGetParams,
    ModelKeyView,
    "Whose key the profile's model calls go out on, the saved key's provider and model, and the"
    " providers a key can be brought to. Never the key.",
)
MODEL_KEY_MODELS = MethodContract(
    "model_key.models",
    ModelKeyModelsParams,
    ModelListView,
    "The models a provider serves to the key that are chat models calling tools, newest first,"
    " Atlas's recommended one marked, read from the provider's own model list with the key typed"
    " or the one saved; Atlas's suggestions when there is no key or the list can't be read."
    " Refused (invalid params) for a provider this Atlas takes no key for. Keeps nothing.",
)
MODEL_KEY_SAVE = MethodContract(
    "model_key.save",
    ModelKeySaveParams,
    ModelKeyView,
    "Check the user's key with its provider in one free read and try the model with one small"
    " call that offers it a tool, then keep the key, sealed, for every later model call; a null"
    " key keeps the one saved for the same provider (and a model server's at the same address),"
    " checked again with the new model. Refused (invalid params) when the provider refuses the"
    " key, has no such model or won't run it, the model can't call tools, or there is no key to"
    " keep; unavailable when the provider can't be asked or the Vault can't be opened. Nothing is"
    " kept unless it works.",
)
MODEL_KEY_TEST = MethodContract(
    "model_key.test",
    ModelKeyTestParams,
    ModelKeyTestView,
    "Ask the provider about the key typed, or the one saved for it, in the same free read Save"
    " makes, and say in a sentence whether it works; for the user's own model server, check it"
    " again at its address with its model. Keeps and changes nothing.",
)
MODEL_KEY_REMOVE = MethodContract(
    "model_key.remove",
    ModelKeyRemoveParams,
    ModelKeyView,
    "Forget the user's key: calls go out on Atlas's key again, unless the Plan is the own-key one.",
)

MODEL_KEY_USE_SUBSCRIPTION = MethodContract(
    "model_key.use_subscription",
    ModelKeyUseSubscriptionParams,
    ModelKeyView,
    "Check the subscription named, then run the user's chats on it in place of any other: for"
    " Claude, that the user's own Claude Code is installed and signed in to a Claude plan, with"
    " one small turn on it (or the pasted token from `claude setup-token`); for ChatGPT, that"
    " their own Codex is installed and signed in with ChatGPT, asked without a turn. Saving a"
    " key, or leaving it, switches them back. Refused (invalid params), in the user's words, when"
    " the program is missing, signed out or on an API key, the token isn't taken, or a token is"
    " given for ChatGPT; unavailable when it can't be reached or the Vault can't be opened."
    " Nothing is kept unless it works.",
)
MODEL_KEY_LEAVE_SUBSCRIPTION = MethodContract(
    "model_key.leave_subscription",
    ModelKeyLeaveSubscriptionParams,
    ModelKeyView,
    "Stop running the user's chats on their subscription and forget any token: they run on the"
    " saved key again, or Atlas's.",
)

MODEL_KEY_PROGRAMS = MethodContract(
    "model_key.programs",
    ModelKeyProgramsParams,
    ModelKeyProgramsView,
    "Whether the user's own Claude Code and Codex are installed and signed in to their plan on the"
    " engine's computer, as each program says, with no turn spent; and the commands that install"
    " and sign in each there. For an app on another computer, whose own programs the engine"
    " never runs.",
)

MODEL_KEY_LOCAL_SERVERS = MethodContract(
    "model_key.local_servers",
    ModelKeyLocalServersParams,
    ModelKeyLocalServersView,
    "Local model servers detected on standard loopback ports (Ollama :11434 and LM Studio :1234)"
    " on self-hosted Atlas, with their tool-capable models. Empty on hosted Atlas.",
)

MODEL_KEY_SAVE_BACKGROUND = MethodContract(
    "model_key.save_background",
    ModelKeySaveParams,
    ModelKeyView,
    "Check and save a dedicated model for background runs (routines, wake-ups, hourly rounds,"
    " memory upkeep) without changing the primary chat model or active subscription.",
)
MODEL_KEY_REMOVE_BACKGROUND = MethodContract(
    "model_key.remove_background",
    ModelKeyRemoveParams,
    ModelKeyView,
    "Forget the dedicated background model so background runs use the primary model again.",
)
MODEL_KEY_SAVE_SUBAGENT = MethodContract(
    "model_key.save_subagent",
    ModelKeySaveSubagentParams,
    ModelKeyView,
    "Check and save a dedicated model for interactive subagents, either a faster model on the"
    " active Claude or ChatGPT subscription or any API provider or local model server.",
)
MODEL_KEY_REMOVE_SUBAGENT = MethodContract(
    "model_key.remove_subagent",
    ModelKeyRemoveParams,
    ModelKeyView,
    "Forget the dedicated subagent model so subagents use the primary model again.",
)
MODEL_KEY_SET_EFFORT = MethodContract(
    "model_key.set_effort",
    ModelKeySetEffortParams,
    ModelKeyView,
    "Set the reasoning effort used for interactive chats (Low, Medium, High, or Max) across"
    " subscriptions, API keys, and local servers.",
)

MODEL_KEY_METHODS = (
    MODEL_KEY_GET,
    MODEL_KEY_MODELS,
    MODEL_KEY_SAVE,
    MODEL_KEY_TEST,
    MODEL_KEY_REMOVE,
    MODEL_KEY_SAVE_BACKGROUND,
    MODEL_KEY_REMOVE_BACKGROUND,
    MODEL_KEY_SAVE_SUBAGENT,
    MODEL_KEY_REMOVE_SUBAGENT,
    MODEL_KEY_USE_SUBSCRIPTION,
    MODEL_KEY_LEAVE_SUBSCRIPTION,
    MODEL_KEY_SET_EFFORT,
    MODEL_KEY_PROGRAMS,
    MODEL_KEY_LOCAL_SERVERS,
)
