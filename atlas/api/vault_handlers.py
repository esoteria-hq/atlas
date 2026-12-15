"""Settings › Vault over /ws (ws.HANDLERS takes them from VAULT_ANSWERS): the user's Vault
entries listed, added, edited whole and removed (`store.vault`); a login's password is never
answered, only replaced."""

from __future__ import annotations

import hashlib
import sys
from typing import TYPE_CHECKING

from pydantic import ValidationError

from atlas import config, key_file
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.vault import (
    ContactDetails,
    VaultDeleteParams,
    VaultDeleteResult,
    VaultEntry,
    VaultExportBackupParams,
    VaultExportBackupResult,
    VaultImportBackupParams,
    VaultImportBackupResult,
    VaultKeySource,
    VaultListParams,
    VaultListResult,
    VaultLogin,
    VaultPaymentCard,
    VaultSaveLoginParams,
    VaultSaveParams,
    VaultSavePaymentCardParams,
    VaultStatusParams,
    VaultStatusResult,
    VaultTotpCodeParams,
    VaultTotpCodeResult,
    VaultUpdateLoginParams,
    VaultUpdateParams,
    VaultUpdatePaymentCardParams,
)
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.integrations import tokens
from atlas.store import vault
from atlas.store.vault import EntryUnreadable, NoSuchEntry, VaultUnavailable
from atlas.vault_backup import BackupError, open_backup, seal_backup
from atlas.vault_entries import ContactDetails as VaultContactDetails
from atlas.vault_entries import LoginDetails, PaymentCardDetails
from atlas.vault_totp import totp_code

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_NO_ENTRY = "That entry isn't in the Vault any more."
_UNREADABLE = "That entry can't be opened with the Vault's key: remove it and save it again."


async def listing(connection: RpcConnection, _: VaultListParams) -> VaultListResult:
    """Every entry, oldest first, the ones that won't open among them as unreadable."""
    database = connection.database
    try:
        listed = [_view(entry) for entry in vault.entries(database)] + [
            VaultEntry(
                id=entry.id,
                kind=entry.kind,
                unreadable=True,
                created_at=entry.created_at,
                updated_at=entry.updated_at,
            )
            for entry in vault.unreadable(database)
        ]
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    return VaultListResult(entries=sorted(listed, key=lambda entry: (entry.created_at, entry.id)))


async def save(connection: RpcConnection, params: VaultSaveParams) -> VaultEntry:
    try:
        return _view(vault.save_contact(connection.database, params.details, now=connection.now()))
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error


async def update(connection: RpcConnection, params: VaultUpdateParams) -> VaultEntry:
    try:
        return _view(
            vault.change_contact(
                connection.database,
                params.id,
                params.details,
                now=connection.now(),
            )
        )
    except EntryUnreadable as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _UNREADABLE) from error
    except NoSuchEntry as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _NO_ENTRY) from error
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error


async def save_login(connection: RpcConnection, params: VaultSaveLoginParams) -> VaultEntry:
    login = LoginDetails.model_validate({**params.login.sealed_form(), "created_by": "user"})
    try:
        return _view(vault.save_login(connection.database, login, now=connection.now()))
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error


async def update_login(connection: RpcConnection, params: VaultUpdateLoginParams) -> VaultEntry:
    edit = params.login
    try:
        saved = vault.login(connection.database, params.id)
        password = edit.password or saved.password
        totp = None if edit.clear_totp else (edit.totp_secret or saved.totp_secret)
        payload: dict[str, object] = {
            **edit.model_dump(exclude={"clear_totp", "totp_secret"}),
            "password": password.get_secret_value(),
        }
        if totp is not None:
            payload["totp_secret"] = totp.get_secret_value()
        login = LoginDetails.model_validate(payload)
        return _view(
            vault.change_login(connection.database, params.id, login, now=connection.now())
        )
    except ValidationError as error:
        wrong = sorted({".".join(map(str, each["loc"])) for each in error.errors()})
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS, f"That login isn't complete: {', '.join(wrong)}."
        ) from None
    except EntryUnreadable as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _UNREADABLE) from error
    except NoSuchEntry as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _NO_ENTRY) from error
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error


async def delete(connection: RpcConnection, params: VaultDeleteParams) -> VaultDeleteResult:
    try:
        vault.delete(connection.database, params.id)
    except NoSuchEntry as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _NO_ENTRY) from error
    return VaultDeleteResult(deleted=params.id)


def _view(entry: vault.VaultEntry) -> VaultEntry:
    details = entry.details
    contact = (
        ContactDetails.model_validate(details.model_dump())
        if isinstance(details, VaultContactDetails)
        else None
    )
    login = (
        VaultLogin.model_validate(
            {
                **details.model_dump(exclude={"password", "totp_secret"}),
                "has_totp": details.totp_secret is not None,
            }
        )
        if isinstance(details, LoginDetails)
        else None
    )
    payment_card = (
        VaultPaymentCard(
            brand=details.brand,
            last4=details.last4,
            expiry_month=details.expiry_month,
            expiry_year=details.expiry_year,
            cardholder_name=details.cardholder_name,
            billing_postal_code=details.billing_postal_code,
            billing_country=details.billing_country,
            wallet_kind=details.wallet_kind,
            nickname=details.nickname,
            hint=details.hint,
        )
        if isinstance(details, PaymentCardDetails)
        else None
    )
    return VaultEntry(
        id=entry.id,
        kind=entry.kind,
        contact=contact,
        login=login,
        payment_card=payment_card,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
    )


def _key_source(
    env_key: str | None,
    filed_key: str | None,
    *,
    os_key: tuple[str, str] | None = None,
    platform: str | None = None,
) -> VaultKeySource:
    current = sys.platform if platform is None else platform
    if filed_key:
        return "key_file"
    local_vault = config.capabilities().local_vault_key_management
    if env_key and current == "darwin" and local_vault:
        return "keychain"
    if os_key and local_vault and (not env_key or os_key[0] == env_key):
        source = os_key[1]
        if source in ("keychain", "secret_service", "credential_manager"):
            return source
    if env_key:
        return "environment"
    return "missing"


async def status(connection: RpcConnection, _: VaultStatusParams) -> VaultStatusResult:
    """Health, source, and non-secret SHA-256 prefix fingerprint of this profile's Vault key."""
    env_key = config.secret(vault.KEY_NAME)
    filed_key = key_file.values((vault.KEY_NAME,)).get(vault.KEY_NAME, "").strip() or None
    local_vault = config.capabilities().local_vault_key_management
    os_key = (
        key_file.os_keychain_vault_key()
        if (local_vault and not filed_key and sys.platform != "darwin")
        else None
    )
    raw = env_key or filed_key or (os_key[0] if os_key else None)
    source = _key_source(env_key, filed_key, os_key=os_key)
    key_bytes = tokens.vault_key_bytes(raw) if raw else None
    fingerprint = hashlib.sha256(key_bytes).hexdigest()[:12] if key_bytes else None
    sealed_entries = 0
    unreadable_entries = 0
    available = False
    try:
        sealed_entries = len(vault.entries(connection.database))
        unreadable_entries = len(vault.unreadable(connection.database))
        available = True
    except VaultUnavailable:
        available = False
    backup_command = key_file.vault_backup_command(source) if local_vault and available else None
    return VaultStatusResult(
        available=available,
        source=source,
        key_fingerprint=fingerprint,
        sealed_entries=sealed_entries,
        unreadable_entries=unreadable_entries,
        sealed_files=len(tokens.sealed_files()),
        backup_command=backup_command,
    )


async def current_totp(
    connection: RpcConnection, params: VaultTotpCodeParams
) -> VaultTotpCodeResult:
    """Compute the current TOTP code for a saved login without returning its TOTP secret."""
    try:
        saved = vault.login(connection.database, params.id)
    except EntryUnreadable as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _UNREADABLE) from error
    except NoSuchEntry as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _NO_ENTRY) from error
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    if saved.totp_secret is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That login has no authenticator key.")
    code, remaining, period = totp_code(saved.totp_secret.get_secret_value(), now=connection.now())
    return VaultTotpCodeResult(code=code, seconds_remaining=remaining, period=period)


async def export_backup(
    connection: RpcConnection, params: VaultExportBackupParams
) -> VaultExportBackupResult:
    """Create a passphrase-encrypted portable backup of readable Vault entries."""
    try:
        items = [(entry.kind, entry.details) for entry in vault.entries(connection.database)]
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    try:
        bundle = seal_backup(items, params.passphrase.get_secret_value())
    except BackupError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return VaultExportBackupResult(bundle=bundle, entry_count=len(items))


def _contact_signature(details: VaultContactDetails) -> tuple[object, ...]:
    return (
        details.label.casefold(),
        details.name.casefold(),
        tuple(each.casefold() for each in details.addresses),
        tuple(each.casefold() for each in details.phones),
        tuple(each.casefold() for each in details.emails),
    )


def _login_keys(details: LoginDetails) -> set[tuple[str, str]]:
    user = details.username.strip().casefold()
    return {(site, user) for site in details.sites}


def _payment_card_signature(details: PaymentCardDetails) -> tuple[object, ...]:
    digest = hashlib.sha256(details.number.get_secret_value().encode("utf-8")).hexdigest()
    return (digest, details.expiry_month, details.expiry_year, details.wallet_kind)


async def import_backup(
    connection: RpcConnection, params: VaultImportBackupParams
) -> VaultImportBackupResult:
    """Restore Vault entries from a passphrase-encrypted portable backup, skipping duplicates."""
    try:
        incoming = open_backup(params.bundle, params.passphrase.get_secret_value())
    except BackupError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    try:
        existing = vault.entries(connection.database)
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error

    seen = _seen_signatures(existing)
    imported = 0
    skipped = 0
    now = connection.now()
    for kind, details in incoming:
        if _import_entry(connection, kind, details, seen, now):
            imported += 1
        else:
            skipped += 1
    return VaultImportBackupResult(imported=imported, skipped=skipped)


def _seen_signatures(
    existing: list[vault.VaultEntry],
) -> tuple[set[tuple[object, ...]], set[tuple[str, str]], set[tuple[object, ...]]]:
    contacts: set[tuple[object, ...]] = set()
    logins: set[tuple[str, str]] = set()
    cards: set[tuple[object, ...]] = set()
    for entry in existing:
        if isinstance(entry.details, LoginDetails):
            logins |= _login_keys(entry.details)
        elif isinstance(entry.details, PaymentCardDetails):
            cards.add(_payment_card_signature(entry.details))
        else:
            contacts.add(_contact_signature(entry.details))
    return contacts, logins, cards


def _import_entry(
    connection: RpcConnection,
    kind: str,
    details: VaultContactDetails | LoginDetails | PaymentCardDetails,
    seen: tuple[set[tuple[object, ...]], set[tuple[str, str]], set[tuple[object, ...]]],
    now: float,
) -> bool:
    seen_contacts, seen_logins, seen_cards = seen
    imported = False
    if kind == "login" and isinstance(details, LoginDetails):
        keys = _login_keys(details)
        if not (keys & seen_logins):
            vault.save_login(connection.database, details, now=now)
            seen_logins |= keys
            imported = True
    elif kind == "payment_card" and isinstance(details, PaymentCardDetails):
        sig = _payment_card_signature(details)
        if sig not in seen_cards:
            vault.save_payment_card(connection.database, details, now=now)
            seen_cards.add(sig)
            imported = True
    elif kind == "contact" and isinstance(details, VaultContactDetails):
        sig = _contact_signature(details)
        if sig not in seen_contacts:
            vault.save_contact(connection.database, details, now=now)
            seen_contacts.add(sig)
            imported = True
    return imported


def _validation_problem(prefix: str, error: ValidationError) -> str:
    wrong = sorted({".".join(map(str, each["loc"])) for each in error.errors()})
    return f"{prefix}: {', '.join(wrong)}."


async def save_payment_card(
    connection: RpcConnection, params: VaultSavePaymentCardParams
) -> VaultEntry:
    card = params.card
    try:
        details = PaymentCardDetails.model_validate(
            {
                **card.model_dump(exclude={"number", "cvc"}),
                "number": card.number.get_secret_value(),
                "cvc": card.cvc.get_secret_value(),
            }
        )
    except ValidationError as error:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            _validation_problem("That payment card isn't valid", error),
        ) from None
    try:
        return _view(vault.save_payment_card(connection.database, details, now=connection.now()))
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error


async def update_payment_card(
    connection: RpcConnection, params: VaultUpdatePaymentCardParams
) -> VaultEntry:
    edit = params.card
    try:
        saved = vault.payment_card(connection.database, params.id)
        number = edit.number or saved.number
        cvc = edit.cvc or saved.cvc
        details = PaymentCardDetails.model_validate(
            {
                **edit.model_dump(exclude={"number", "cvc"}),
                "number": number.get_secret_value(),
                "cvc": cvc.get_secret_value(),
            }
        )
        return _view(
            vault.change_payment_card(connection.database, params.id, details, now=connection.now())
        )
    except ValidationError as error:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            _validation_problem("That payment card isn't valid", error),
        ) from None
    except EntryUnreadable as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _UNREADABLE) from error
    except NoSuchEntry as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _NO_ENTRY) from error
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error


VAULT_ANSWERS = (
    rpc("vault.list", listing, "Every entry in the user's Vault, oldest first."),
    rpc("vault.save", save, "Add a contact entry to the Vault."),
    rpc("vault.update", update, "Replace a contact entry with the user's edit of it."),
    rpc("vault.save_login", save_login, "Add a login the user typed to the Vault."),
    rpc(
        "vault.update_login",
        update_login,
        ("Replace a login with the user's edit of it; no password keeps the saved one."),
    ),
    rpc(
        "vault.save_payment_card",
        save_payment_card,
        "Add a sealed payment card the user typed to the Vault.",
    ),
    rpc(
        "vault.update_payment_card",
        update_payment_card,
        "Update a sealed payment card; blank number or CVC keeps the saved one.",
    ),
    rpc("vault.delete", delete, "Remove an entry from the Vault."),
    rpc(
        "vault.status",
        status,
        "Health, source, and non-secret fingerprint of this profile's Vault key.",
    ),
    rpc(
        "vault.totp_code",
        current_totp,
        ("Current one-time 2FA code for a saved login; never reveals the TOTP secret."),
    ),
    rpc(
        "vault.export_backup",
        export_backup,
        "Create a passphrase-encrypted portable backup of readable Vault entries.",
    ),
    rpc(
        "vault.import_backup",
        import_backup,
        "Restore Vault entries from a passphrase-encrypted portable backup.",
    ),
)
