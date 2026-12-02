"""The floor under every card that spends money or credits (a purchase, a credit spend, a Sales
quote's Pay and start, a Finance card that moves money: `MOVES_MONEY`;
`.scratch/approvals-auto-review/issues/11-purchases-need-a-passkey.md`,
`docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md`): what it pays (the shop,
the exact amount, the payment method), and its yes only with the user's press plus a signature
from the passkey they registered on that computer, over a one-time challenge the engine issued for
exactly that card, revision and charge. No rule, permission level or Auto Review decision reaches
past it: a scoped run (`by` None) and a spoken approve never pay.

A challenge is canonical JSON bytes the passkey signs as they are: es256 (a Mac's Secure Enclave
P-256 key, an X9.62 DER signature) or rs256 (Windows Hello's RSA key, PKCS#1 v1.5), each over
SHA-256."""

import base64
import json
import secrets
import sqlite3
from dataclasses import dataclass
from typing import cast

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

from atlas.approvals import app_spends, purchases, sales_quotes
from atlas.approvals.card_refusals import CardRefused
from atlas.approvals.spent import credits
from atlas.card_kinds import CardKind
from atlas.store import passkeys
from atlas.store.approvals import Card, DecidedBy, JsonObject
from atlas.store.site_buttons import site_amount, site_cancels, site_pays

# Long enough for Touch ID and a second try, short enough that a signature is of this moment.
CHALLENGE_LASTS = 300.0
NOT_SIGNED = "Your passkey didn't sign this purchase, so nothing was paid. Approve it again."
CHANGED = "This purchase changed since you approved it, so nothing was paid. Approve it again."
ONLY_YOURS = "Only your Approve, with your passkey, pays for this."
NOT_KNOWN = "Not known"
UNREAD = "Atlas couldn't read how much this pays, so you can pay it on the page yourself."

# The Finance card changes (`finance.write`) that move money or change what a customer pays: a
# refund, and a subscription cancelled or moved to another price. Every other change (a customer,
# a draft invoice, a memo) moves none and goes on the user's click alone.
MOVES_MONEY = frozenset({"refund", "subscription_cancel", "subscription_price_change"})


@dataclass(frozen=True)
class Charge:
    """What a card pays, as its card shows it and its challenge names it."""

    shop: str
    amount: str
    method: str


@dataclass(frozen=True)
class PasskeyAssertion:
    """The desktop's answer to a challenge: which one, and the passkey's signature over it."""

    challenge_id: str
    signature: bytes


class NeedsAPasskey(CardRefused):
    """A pressed Approve on a card that spends, without the passkey's signature: nothing changes,
    and the desktop asks for the passkey."""

    def __init__(self) -> None:
        super().__init__("Approve this with your passkey.")


class NoPasskey(CardRefused):
    """The computer asking has no passkey yet: it registers one first."""

    def __init__(self) -> None:
        super().__init__("No passkeys yet. Add one to approve purchases from this computer.")


def charge_of(kind: CardKind, payload: JsonObject) -> Charge | None:
    """What a card of `kind` showing `payload` pays; None for a card that spends nothing."""
    match kind:
        case "finance.buy":
            amount = cast(JsonObject, payload["amount"])
            return Charge(
                str(payload["merchant"]), str(amount["display"]), purchases.card_words(payload)
            )
        case "credits.spend":
            return _credit_charge(payload)
        case "sales.quote":
            maximum = sales_quotes.dollars(int(payload["maximum"]))
            return Charge("Atlas", f"Up to {maximum}", "Your Atlas balance")
        case "tool.action" if _effect_kind(payload) == "spend":
            # An app or MCP call its effect check read as spending; the amount is the app's.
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
    """Why a yes on a card of `kind` showing `payload` is refused whoever presses it, for its card
    to say before any press (`challenge` and `check` refuse it); None when it can go."""
    return UNREAD if _unread(kind, payload) else None


def _unread(kind: CardKind, payload: JsonObject) -> bool:
    """A website's Pay whose button and page name no one amount: a passkey's yes would sign no
    amount the user saw, so nothing pays it. A cancel ("Cancel subscription") pays none."""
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
    """A one-time challenge for `device_id`'s passkey to sign before `card` (showing `payload`,
    with the user's edits) pays. Raises NoPasskey when that computer has none yet, and
    CardRefused for a card that spends nothing or a website's Pay of no amount Atlas could read."""
    charge = charge_of(card.kind, payload)
    if charge is None:
        raise CardRefused("This card doesn't pay for anything.")
    if _unread(card.kind, payload):
        raise CardRefused(UNREAD)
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


def check(
    database: sqlite3.Connection,
    card: Card,
    payload: JsonObject,
    passkey: PasskeyAssertion | None,
    *,
    by: DecidedBy | None,
    now: float,
) -> None:
    """Refuse a yes on a card that spends unless the user pressed it and `passkey` signs, with
    the computer's registered key, an untaken challenge for this card, revision and charge (as
    `payload` has it). Takes the challenge, so it is good once (the caller's transaction gives it
    back if the yes fails after). A card that spends nothing passes."""
    charge = charge_of(card.kind, payload)
    if charge is None:
        return
    if _unread(card.kind, payload):
        raise CardRefused(UNREAD)
    if by != "pressed":
        raise CardRefused(ONLY_YOURS)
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
        raise CardRefused(CHANGED)


def fits(public_key: bytes, algorithm: str) -> bool:
    """Whether `public_key` (DER SubjectPublicKeyInfo) is a key `algorithm` signs with: a P-256
    key for es256, an RSA key of at least 2048 bits for rs256."""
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
    """Base64 from the wire; ValueError for anything else."""
    return base64.b64decode(value, validate=True)
