"""Approving a purchase with this computer's passkey: its RPC descriptors."""

from atlas.api.contracts.passkeys import (
    PasskeyBeginParams,
    PasskeyBeginResult,
    PasskeyRegisterParams,
    PasskeyRegisterResult,
)
from atlas.api.contracts.registry_types import MethodContract

PASSKEY_BEGIN = MethodContract(
    "passkey.begin",
    PasskeyBeginParams,
    PasskeyBeginResult,
    "Before an Approve (or Try again) on a card with a `charge`: a one-time challenge for this"
    " computer's passkey naming the card, its revision and its charge as the edits make it,"
    " good once for five minutes; or `registered` false with no challenge when this computer"
    " has no passkey yet. A card that spends nothing, one no longer waiting, a changed"
    " revision or edits it can't take are refused (invalid params).",
)
PASSKEY_REGISTER = MethodContract(
    "passkey.register",
    PasskeyRegisterParams,
    PasskeyRegisterResult,
    "Keep this computer's passkey, once: a computer that has one already, or a key that isn't"
    " one of its algorithm, is refused (invalid params).",
)

PASSKEY_METHODS = (
    PASSKEY_BEGIN,
    PASSKEY_REGISTER,
)
