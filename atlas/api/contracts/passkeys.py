"""Approving a purchase with this computer's passkey: registering the passkey once, and the
one-time challenge an Approve on a card that spends is signed over (`approvals.spend_approval`)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.approval_edits import ApprovalEdits
from atlas.api.contracts.approval_money import CardCharge
from atlas.api.contracts.request_keys import Keyed

# es256: a P-256 key in a Mac's Secure Enclave; rs256: a Windows Hello key.
type PasskeyAlgorithm = Literal["es256", "rs256"]


class PasskeyBeginParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: str
    expected_revision: int = Field(
        default=1,
        ge=1,
        description=(
            "The revision the user sees: the challenge names it, and a card changed since "
            "is refused."
        ),
    )
    device_id: str = Field(
        min_length=1,
        max_length=128,
        description="This computer, as the device line knows it (`window.atlas.thisDevice()`).",
    )
    edits: ApprovalEdits | None = Field(
        default=None,
        description=(
            "The edits the Approve will carry: the challenge names the charge as they make it."
        ),
    )


class PasskeyBeginResult(BaseModel):
    """A challenge for this computer's passkey, or `registered` false with none: this computer
    has no passkey yet ("No passkeys yet. Add one to approve purchases from this computer.")."""

    model_config = ConfigDict(extra="forbid")

    registered: bool
    charge: CardCharge
    challenge_id: str | None = None
    challenge: str | None = Field(
        default=None,
        description=(
            "Base64 of the exact bytes to sign: canonical JSON naming the card, its "
            "revision, the shop, amount and payment method, and a nonce. Good once, for "
            "five minutes."
        ),
    )


class PasskeyRegisterParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    device_id: str = Field(min_length=1, max_length=128)
    public_key: str = Field(
        min_length=1,
        max_length=4096,
        description="Base64 DER SubjectPublicKeyInfo, as the desktop's helper made it.",
    )
    algorithm: PasskeyAlgorithm


class PasskeyRegisterResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    registered: Literal[True] = True
