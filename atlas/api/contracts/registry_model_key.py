"""Settings › Model: the RPC descriptors that read, save and remove the user's own model key, and
choose or leave a subscription of the user's (Claude or ChatGPT) for their chats."""

from atlas.api.contracts.model_key import (
    ModelKeyGetParams,
    ModelKeyLeaveSubscriptionParams,
    ModelKeyRemoveParams,
    ModelKeySaveParams,
    ModelKeyUseSubscriptionParams,
    ModelKeyView,
)
from atlas.api.contracts.registry_types import MethodContract

MODEL_KEY_GET = MethodContract(
    "model_key.get",
    ModelKeyGetParams,
    ModelKeyView,
    "Whose key the profile's model calls go out on, the saved key's provider and model, and the"
    " providers a key can be brought to. Never the key.",
)
MODEL_KEY_SAVE = MethodContract(
    "model_key.save",
    ModelKeySaveParams,
    ModelKeyView,
    "Check the user's key with its provider in one free read, then keep it, sealed, for every"
    " later model call; a null key keeps the one saved for the same provider (and a model"
    " server's at the same address), checked again with the new model. Refused (invalid params)"
    " when the provider refuses it or there is no key to keep; unavailable when the provider"
    " can't be asked or the Vault can't be opened. Nothing is kept unless it works.",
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

MODEL_KEY_METHODS = (
    MODEL_KEY_GET,
    MODEL_KEY_SAVE,
    MODEL_KEY_REMOVE,
    MODEL_KEY_USE_SUBSCRIPTION,
    MODEL_KEY_LEAVE_SUBSCRIPTION,
)
