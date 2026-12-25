"""The floor under every card that spends money or credits: its yes needs the user's press plus
their passkey's signature over a one-time challenge for exactly that card, revision and charge
(docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md)."""

import base64
import json
import secrets
import sqlite3
from dataclasses import dataclass
from typing import cast

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

from atlas.approvals import app_spends, purchases
from atlas.approvals.card_refusals import CardRefused
from atlas.approvals.spent import credits
from atlas.card_kinds import CardKind
from atlas.integrations.cloud_computer_checkout import (
    HandedBackCause,
    handed_back_explanation,
    handed_back_message,
)
from atlas.store import passkeys
from atlas.store.approvals import Card, DecidedBy, JsonObject
from atlas.store.site_buttons import site_amount, site_cancels, site_pays

# Seconds: long enough for Touch ID and a second try, short enough that a signature is of this
# moment.
CHALLENGE_LASTS = 300.0
NOT_SIGNED = "Your passkey didn't sign this purchase, so nothing was paid. Approve it again."
CHANGED = "This purchase changed since you approved it, so nothing was paid. Approve it again."
ONLY_YOURS = "Only your Approve, with your passkey, pays for this."
NOT_KNOWN = "Not known"
NO_AMOUNT_SHOWN = "Atlas couldn't read how much this pays, so you can pay it on the page yourself."

MOVES_MONEY = frozenset({"refund", "subscription_cancel", "subscription_price_change"})


@dataclass(frozen=True)
class Charge:
    shop: str
    amount: str
    method: str


@dataclass(frozen=True)
class PasskeyAssertion:
    challenge_id: str
    signature: bytes


class NeedsAPasskey(CardRefused):
    def __init__(self) -> None:
        super().__init__("Approve this with your passkey.")


class NoPasskey(CardRefused):
    def __init__(self) -> None:
        super().__init__("No passkeys yet. Add one to approve purchases from this computer.")


class CheckoutHandedBack(CardRefused):
    """Raised when a checkout check or auto-approve guard hands approval back to the user."""

    def __init__(self, cause: HandedBackCause, message: str | None = None) -> None:
        self.handed_back_cause: HandedBackCause = cause
        self.handed_back_reason: str = handed_back_explanation(cause)
        super().__init__(message or handed_back_message(cause))


def hand_back_for_checkout(cause: HandedBackCause, *, detail: str = "") -> CheckoutHandedBack:
    """Create a `CheckoutHandedBack` refusal carrying the structured cause and plain explanation."""
    return CheckoutHandedBack(cause, handed_back_message(cause, detail))


def handed_back_cause_of(error: BaseException) -> HandedBackCause | None:
    """Extract the structured `HandedBackCause` from a refusal, or None when absent."""
    return error.handed_back_cause if isinstance(error, CheckoutHandedBack) else None


def charge_of(kind: CardKind, payload: JsonObject) -> Charge | None:
    """None for a card that spends nothing."""
    match kind:
        case "finance.buy":
            amount = cast(JsonObject, payload["amount"])
            return Charge(
                str(payload["merchant"]), str(amount["display"]), purchases.card_words(payload)
            )
        case "credits.spend":
            return _credit_charge(payload)
        case "tool.action" if _effect_kind(payload) == "spend":
            account = str(cast(JsonObject, payload["context"]).get("account") or "The app")
            return Charge(account, NOT_KNOWN, f"Your {account} account")
        case "browser.send" if site_pays(payload):
            shop = str(payload.get("site") or "The website")
            return Charge(shop, site_amount(payload) or NOT_KNOWN, NOT_KNOWN)
        case "finance.write" if payload.get("action") in MOVES_MONEY:
            app = str(payload["app"])
            money = payload.get("money")
            amount = str(cast(JsonObject, money)["display"]) if isinstance(money, dict) else None
            return Charge(app, amount or NOT_KNOWN, f"Your {app} account")
        case _:
            return None


def refusal(kind: CardKind, payload: JsonObject) -> str | None:
    """Why a yes is refused whoever presses it, for the card to say before any press; None when
    it can go."""
    return NO_AMOUNT_SHOWN if _pays_no_amount_shown(kind, payload) else None


def _pays_no_amount_shown(kind: CardKind, payload: JsonObject) -> bool:
    return kind == "browser.send" and site_amount(payload) is None and not site_cancels(payload)


def _effect_kind(payload: JsonObject) -> object:
    context = payload.get("context")
    effect = cast(JsonObject, context).get("effect") if isinstance(context, dict) else None
    return cast(JsonObject, effect).get("kind") if isinstance(effect, dict) else None


def _credit_charge(payload: JsonObject) -> Charge:
    app = str(payload["app"])
    estimate = payload.get("estimated_credits")
    if estimate is None:
        amount = str(payload.get("cost_in_words") or NOT_KNOWN)
    else:
        up_to = payload["work"] == app_spends.WORK and bool(payload.get("up_to"))
        unit = "credit" if float(estimate) == 1 else "credits"
        amount = f"{'Up to ' if up_to else ''}{credits(float(estimate))} {unit}"
    return Charge(app, amount, f"Your {app} credits")


def challenge(
    database: sqlite3.Connection,
    card: Card,
    payload: JsonObject,
    *,
    device_id: str,
    now: float,
) -> passkeys.Challenge:
    """Raises NoPasskey when that computer has none yet, and CardRefused for a card that spends
    nothing or a website's Pay of no amount Atlas could read."""
    charge = charge_of(card.kind, payload)
    if charge is None:
        raise CardRefused("This card doesn't pay for anything.")
    if card.kind == "finance.buy" and (
        prior := purchases.unconfirmed_store_order_for_card(database, card)
    ):
        raise CardRefused(purchases.double_pay_blocked(prior))
    if _pays_no_amount_shown(card.kind, payload):
        raise CardRefused(NO_AMOUNT_SHOWN)
    if passkeys.passkey_of(database, device_id) is None:
        raise NoPasskey()
    words = {
        "atlas": "Approve a purchase",
        "card": card.id,
        "revision": card.content_revision,
        "device": device_id,
        "shop": charge.shop,
        "amount": charge.amount,
        "method": charge.method,
        "nonce": secrets.token_urlsafe(32),
    }
    return passkeys.issue(
        database,
        device_id=device_id,
        card_id=card.id,
        challenge=json.dumps(words, sort_keys=True, separators=(",", ":")).encode(),
        now=now,
        lasts=CHALLENGE_LASTS,
    )


def _check_buy_guard(database: sqlite3.Connection, card: Card) -> None:
    if card.kind == "finance.buy" and (
        prior := purchases.unconfirmed_store_order_for_card(database, card)
    ):
        raise CardRefused(purchases.double_pay_blocked(prior))


def _refuse_buy_setting_changed(card: Card, fallback: str) -> CardRefused:
    if card.kind == "finance.buy":
        return CheckoutHandedBack(
            "setting_changed",
            f"{fallback} {handed_back_message('setting_changed')}",
        )
    return CardRefused(fallback)


def check(
    database: sqlite3.Connection,
    card: Card,
    payload: JsonObject,
    passkey: PasskeyAssertion | None,
    *,
    by: DecidedBy | None,
    now: float,
) -> None:
    """Refuses a yes unless the user pressed it and `passkey` signs an untaken challenge for this
    card, revision and charge. Takes the challenge, so it is good once; the caller's transaction
    gives it back if the yes fails after. A card that spends nothing passes."""
    charge = charge_of(card.kind, payload)
    if charge is None:
        return
    _check_buy_guard(database, card)
    if _pays_no_amount_shown(card.kind, payload):
        raise CardRefused(NO_AMOUNT_SHOWN)
    if by != "pressed":
        raise _refuse_buy_setting_changed(card, ONLY_YOURS)
    if passkey is None:
        raise NeedsAPasskey()
    taken = passkeys.take(database, passkey.challenge_id, now=now)
    if taken is None or taken.card_id != card.id:
        raise CardRefused(NOT_SIGNED)
    registered = passkeys.passkey_of(database, taken.device_id)
    if registered is None or not _signed(registered, taken.challenge, passkey.signature):
        raise CardRefused(NOT_SIGNED)
    said = json.loads(taken.challenge)
    if (
        said["revision"] != card.content_revision
        or Charge(said["shop"], said["amount"], said["method"]) != charge
    ):
        raise _refuse_buy_setting_changed(card, CHANGED)


def fits(public_key: bytes, algorithm: str) -> bool:
    """`public_key` is DER SubjectPublicKeyInfo: a P-256 key for es256, an RSA key of at least
    2048 bits for rs256."""
    try:
        key = serialization.load_der_public_key(public_key)
    except ValueError:
        return False
    if algorithm == "es256":
        return isinstance(key, ec.EllipticCurvePublicKey) and key.curve.name == "secp256r1"
    return algorithm == "rs256" and isinstance(key, rsa.RSAPublicKey) and key.key_size >= 2048


def _signed(registered: passkeys.Passkey, message: bytes, signature: bytes) -> bool:
    if not fits(registered.public_key, registered.algorithm):
        return False
    key = serialization.load_der_public_key(registered.public_key)
    try:
        if isinstance(key, ec.EllipticCurvePublicKey):
            key.verify(signature, message, ec.ECDSA(hashes.SHA256()))
        elif isinstance(key, rsa.RSAPublicKey):
            key.verify(signature, message, padding.PKCS1v15(), hashes.SHA256())
        else:
            return False
    except InvalidSignature:
        return False
    return True


def decoded(value: str) -> bytes:
    """Raises ValueError for anything but base64."""
    return base64.b64decode(value, validate=True)
