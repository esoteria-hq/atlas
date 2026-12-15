"""The Vault on the wire: Settings › Vault's methods (vault.list, vault.save, vault.update,
vault.save_login, vault.update_login, vault.delete) and the arguments of the model's vault tools.

See docs/specs/2026-10-29-cloud-computer.md."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from atlas import vault_entries, vault_passwords
from atlas.api.contracts.request_keys import Keyed

type VaultKind = Literal["contact", "login", "payment_card"]
type WalletKind = vault_entries.WalletKind
type CardBrand = vault_entries.CardBrand


class ContactDetails(vault_entries.ContactDetails):
    """A contact entry: its label (Me, Home, Mom), and at least one of a name, an address, a phone
    or an email; `hint` is its "When to use" line. Spaces are collapsed and blank list items
    dropped as it is saved."""


class ContactChange(vault_entries.ContactChange):
    """Only what changes in a contact entry: a blank or missing field keeps the saved value."""


class PasswordRules(vault_passwords.PasswordRules):
    """A sign-up page's password rules, as the model reads them off the page."""


class NewLogin(vault_entries.NewLogin):
    """A sign-up's login whose password the Vault generates to the page's rules."""


class NewPassword(vault_entries.NewPassword):
    """A new generated password for a sign-up whose page rejected the first one."""


class LoginChange(vault_entries.LoginChange):
    """What the model may change in a login: its nickname and hint, a sign-up's progress, and a
    Secure Form sign-in that worked."""


class PaymentCardChange(vault_entries.PaymentCardChange):
    """What the model may change in a saved payment card: only its nickname and hint."""


class VaultListArguments(vault_entries.VaultListArguments):
    """The `ListVaultEntries` tool's arguments: none."""


class VaultSaveArguments(vault_entries.VaultSaveArguments):
    """The `SaveVaultEntry` tool's arguments: a new contact entry, or a sign-up's generated
    login."""


class VaultUpdateArguments(vault_entries.VaultUpdateArguments):
    """The `EditVaultEntry` tool's arguments: an entry's id and only what changes."""


class VaultDeleteArguments(vault_entries.VaultDeleteArguments):
    """The `DeleteVaultEntry` tool's arguments: an entry's id and its kind."""


class LoginDetails(vault_entries.LoginDetails):
    """A new login the user saves in Settings › Vault: its sites (each written as the user likes,
    kept as its origin), username, password, nickname and "When to use" hint."""


class LoginEdit(BaseModel):
    """A login as the user edited it in Settings › Vault: the whole entry, replacing what is saved,
    except a `password` left out (or null), which keeps the saved one."""

    model_config = ConfigDict(extra="forbid")

    sites: Annotated[list[str], Field(min_length=1, max_length=10)]
    username: Annotated[str, Field(min_length=1, max_length=320)]
    password: Annotated[SecretStr, Field(min_length=1, max_length=4096)] | None = None
    totp_secret: Annotated[SecretStr, Field(min_length=1, max_length=1024)] | None = None
    clear_totp: bool = False
    nickname: Annotated[str, Field(max_length=80)] = ""
    hint: Annotated[str, Field(max_length=300)] = ""


class VaultLogin(BaseModel):
    """A saved login as Settings › Vault lists it: everything but its secrets, which no answer
    holds."""

    model_config = ConfigDict(extra="forbid")

    sites: list[str]
    username: str
    nickname: str
    hint: str
    created_by: vault_entries.LoginCreator
    has_totp: bool = False


class PaymentCardInput(BaseModel):
    """Write-only payment card saved from Settings › Vault."""

    model_config = ConfigDict(extra="forbid")

    number: Annotated[SecretStr, Field(min_length=12, max_length=30)]
    cvc: Annotated[SecretStr, Field(min_length=3, max_length=4)]
    expiry_month: Annotated[int, Field(ge=1, le=12)]
    expiry_year: Annotated[int, Field(ge=2024, le=2100)]
    cardholder_name: Annotated[str, Field(min_length=1, max_length=160)]
    billing_postal_code: Annotated[str, Field(max_length=32)] = ""
    billing_country: Annotated[str, Field(min_length=2, max_length=2)] = "US"
    wallet_kind: WalletKind = "card"
    nickname: Annotated[str, Field(max_length=80)] = ""
    hint: Annotated[str, Field(max_length=300)] = ""


class PaymentCardEdit(BaseModel):
    """Payment card edit from Settings › Vault: blank number or CVC keeps the saved secret."""

    model_config = ConfigDict(extra="forbid")

    number: Annotated[SecretStr, Field(min_length=12, max_length=30)] | None = None
    cvc: Annotated[SecretStr, Field(min_length=3, max_length=4)] | None = None
    expiry_month: Annotated[int, Field(ge=1, le=12)]
    expiry_year: Annotated[int, Field(ge=2024, le=2100)]
    cardholder_name: Annotated[str, Field(min_length=1, max_length=160)]
    billing_postal_code: Annotated[str, Field(max_length=32)] = ""
    billing_country: Annotated[str, Field(min_length=2, max_length=2)] = "US"
    wallet_kind: WalletKind = "card"
    nickname: Annotated[str, Field(max_length=80)] = ""
    hint: Annotated[str, Field(max_length=300)] = ""


class VaultPaymentCard(BaseModel):
    """Non-secret summary of a sealed payment card for Settings › Vault and checkout cards."""

    model_config = ConfigDict(extra="forbid")

    brand: CardBrand
    last4: str
    expiry_month: int
    expiry_year: int
    cardholder_name: str
    billing_postal_code: str
    billing_country: str
    wallet_kind: WalletKind
    nickname: str
    hint: str


class VaultEntry(BaseModel):
    """One saved entry as Settings › Vault shows it: `contact` for a contact, `login` for a login,
    `payment_card` for a payment card; times are Unix seconds. An `unreadable` entry won't open
    with the Vault's key and carries none: the user can only remove it."""

    model_config = ConfigDict(extra="forbid")

    id: str
    kind: VaultKind
    contact: ContactDetails | None = None
    login: VaultLogin | None = None
    payment_card: VaultPaymentCard | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    unreadable: bool = False
    created_at: float
    updated_at: float


class VaultListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VaultListResult(BaseModel):
    """Every entry, oldest first."""

    model_config = ConfigDict(extra="forbid")

    entries: list[VaultEntry]


class VaultSaveParams(Keyed):
    """A new contact entry the user added in Settings › Vault."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["contact"]
    details: ContactDetails


class VaultUpdateParams(Keyed):
    """An entry as the user edited it in Settings › Vault: the whole entry, replacing what is
    saved, so a field left empty is cleared."""

    model_config = ConfigDict(extra="forbid")

    id: Annotated[str, Field(min_length=1)]
    details: ContactDetails


class VaultDeleteParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    id: Annotated[str, Field(min_length=1)]


class VaultDeleteResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deleted: str


class VaultSaveLoginParams(Keyed):
    """A new login the user added in Settings › Vault."""

    model_config = ConfigDict(extra="forbid")

    login: LoginDetails


class VaultUpdateLoginParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    id: Annotated[str, Field(min_length=1)]
    login: LoginEdit


class VaultSavePaymentCardParams(Keyed):
    """A new payment card added by the user in Settings › Vault."""

    model_config = ConfigDict(extra="forbid")

    card: PaymentCardInput


class VaultUpdatePaymentCardParams(Keyed):
    """An existing payment card edited by the user in Settings › Vault."""

    model_config = ConfigDict(extra="forbid")

    id: Annotated[str, Field(min_length=1)]
    card: PaymentCardEdit


type VaultKeySource = Literal[
    "environment", "key_file", "keychain", "secret_service", "credential_manager", "missing"
]


class VaultStatusParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VaultStatusResult(BaseModel):
    """Health, source, and non-secret fingerprint of this profile's Vault key."""

    model_config = ConfigDict(extra="forbid")

    available: bool
    source: VaultKeySource
    key_fingerprint: str | None = None
    sealed_entries: int = 0
    unreadable_entries: int = 0
    sealed_files: int = 0
    backup_command: str | None = None


class VaultTotpCodeParams(BaseModel):
    """Request the current one-time 2FA code for a saved login (never returns the TOTP seed)."""

    model_config = ConfigDict(extra="forbid")

    id: Annotated[str, Field(min_length=1)]


class VaultTotpCodeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    seconds_remaining: int
    period: int


class VaultExportBackupParams(BaseModel):
    """Create a passphrase-encrypted portable backup of all readable Vault entries."""

    model_config = ConfigDict(extra="forbid")

    passphrase: Annotated[SecretStr, Field(min_length=12, max_length=512)]


class VaultExportBackupResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bundle: str
    entry_count: int


class VaultImportBackupParams(Keyed):
    """Restore entries from a passphrase-encrypted portable Vault backup."""

    model_config = ConfigDict(extra="forbid")

    bundle: Annotated[str, Field(min_length=1, max_length=10_485_760)]
    passphrase: Annotated[SecretStr, Field(min_length=1, max_length=512)]


class VaultImportBackupResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    imported: int
    skipped: int
