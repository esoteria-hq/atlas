"""Passphrase-encrypted Vault backup export and restore (scrypt + AES-256-GCM).

Pure leaf above `atlas.vault_entries`: never touches SQLite, files, or RPCs directly.
"""

from __future__ import annotations

import base64
import binascii
import json
import secrets
from collections.abc import Sequence
from typing import Any, cast

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from pydantic import ValidationError

from atlas.vault_entries import ContactDetails, LoginDetails, PaymentCardDetails, VaultKind

FORMAT = "atlas-vault-backup"
VERSION = 1
MIN_PASSPHRASE_LENGTH = 12
_AAD = b"atlas-vault-backup:v1"
_SCRYPT_N = 1 << 15
_SCRYPT_R = 8
_SCRYPT_P = 1
_MAX_SCRYPT_N = 1 << 17
_MAX_BUNDLE_BYTES = 10 * 1024 * 1024


class BackupError(ValueError):
    """A Vault backup could not be created or opened; the message is safe to show the user."""


def _derive_key(passphrase: str, salt: bytes, *, n: int, r: int, p: int) -> bytes:
    kdf = Scrypt(salt=salt, length=32, n=n, r=r, p=p)
    return kdf.derive(passphrase.encode("utf-8"))


def seal_backup(
    entries: Sequence[tuple[str, ContactDetails | LoginDetails | PaymentCardDetails]],
    passphrase: str,
) -> str:
    """Encrypt Vault entries into a portable JSON backup bundle protected by `passphrase`."""
    if len(passphrase) < MIN_PASSPHRASE_LENGTH:
        raise BackupError(
            f"Use a backup passphrase of at least {MIN_PASSPHRASE_LENGTH} characters."
        )
    payload_items: list[dict[str, object]] = []
    for kind, details in entries:
        data = (
            details.sealed_form()
            if isinstance(details, (LoginDetails, PaymentCardDetails))
            else details.model_dump()
        )
        payload_items.append({"kind": kind, "details": data})
    plaintext = json.dumps({"entries": payload_items}, separators=(",", ":")).encode("utf-8")
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(12)
    key = _derive_key(passphrase, salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, _AAD)
    bundle = {
        "format": FORMAT,
        "version": VERSION,
        "kdf": "scrypt",
        "n": _SCRYPT_N,
        "r": _SCRYPT_R,
        "p": _SCRYPT_P,
        "salt": base64.b64encode(salt).decode("ascii"),
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
    }
    return json.dumps(bundle, indent=2) + "\n"


def open_backup(
    bundle_text: str, passphrase: str
) -> list[tuple[VaultKind, ContactDetails | LoginDetails | PaymentCardDetails]]:
    """Decrypt and validate a portable Vault backup bundle using `passphrase`."""
    if len(bundle_text.encode("utf-8")) > _MAX_BUNDLE_BYTES:
        raise BackupError("That backup file is too large.")
    try:
        raw = json.loads(bundle_text)
    except ValueError as error:
        raise BackupError("That file isn't a valid Vault backup.") from error
    if not isinstance(raw, dict):
        raise BackupError("That file isn't a valid Vault backup.")
    data = cast(dict[str, Any], raw)
    if (
        data.get("format") != FORMAT
        or data.get("version") != VERSION
        or data.get("kdf") != "scrypt"
    ):
        raise BackupError("That file isn't a supported Atlas Vault backup.")
    n = data.get("n")
    r = data.get("r")
    p = data.get("p")
    if (
        not isinstance(n, int)
        or not isinstance(r, int)
        or not isinstance(p, int)
        or n < 1024
        or n > _MAX_SCRYPT_N
        or (n & (n - 1)) != 0
        or not (1 <= r <= 16)
        or not (1 <= p <= 4)
    ):
        raise BackupError("That backup has invalid encryption parameters.")
    try:
        salt = base64.b64decode(str(data["salt"]), validate=True)
        nonce = base64.b64decode(str(data["nonce"]), validate=True)
        ciphertext = base64.b64decode(str(data["ciphertext"]), validate=True)
    except (KeyError, binascii.Error, ValueError) as error:
        raise BackupError("That backup file is damaged.") from error
    if len(salt) != 16 or len(nonce) != 12:
        raise BackupError("That backup file is damaged.")
    key = _derive_key(passphrase, salt, n=n, r=r, p=p)
    try:
        plaintext = AESGCM(key).decrypt(nonce, ciphertext, _AAD)
    except InvalidTag as error:
        raise BackupError("Wrong passphrase or damaged backup file.") from error
    try:
        parsed = json.loads(plaintext.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise BackupError("That backup file is damaged.") from error
    raw_entries = cast(dict[str, Any], parsed).get("entries") if isinstance(parsed, dict) else None
    if not isinstance(raw_entries, list):
        raise BackupError("That backup file is damaged.")
    restored: list[tuple[VaultKind, ContactDetails | LoginDetails | PaymentCardDetails]] = []
    for item in cast(list[object], raw_entries):
        if not isinstance(item, dict):
            raise BackupError("That backup file contains an invalid entry.")
        entry_map = cast(dict[str, Any], item)
        kind = entry_map.get("kind")
        details = entry_map.get("details")
        try:
            if kind == "contact":
                restored.append(("contact", ContactDetails.model_validate(details)))
            elif kind == "login":
                restored.append(("login", LoginDetails.model_validate(details)))
            elif kind == "payment_card":
                restored.append(("payment_card", PaymentCardDetails.model_validate(details)))
            else:
                raise BackupError("That backup file contains an unknown entry type.")
        except ValidationError as error:
            raise BackupError("That backup file contains an invalid entry.") from error
    return restored
