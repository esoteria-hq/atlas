"""What the Vault holds and what its tools take: a contact entry's details, a login's, a change to
either, the fill references that stand for a login's username and password, and each vault tool's
arguments. A leaf shared by the store (`store.vault`), the tools (`tools.vault`,
`tools.browser_fill`) and the wire contracts (`api/contracts/vault.py`, which the desktop's types
come from), since the tools may not import the API (docs/specs/2026-10-29-cloud-computer.md, The
Vault)."""

import re
from typing import Annotated, Literal, Self, cast

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

from atlas.vault_passwords import PasswordRules
from atlas.vault_totp import normalize_totp_secret, totp_code
from atlas.web_origins import site_origin

type VaultKind = Literal["contact", "login", "payment_card"]
type WalletKind = Literal["card", "shop_pay"]
type CardBrand = Literal[
    "Visa",
    "Mastercard",
    "American Express",
    "Discover",
    "JCB",
    "Diners Club",
    "UnionPay",
    "Card",
]
# Who made a login: the user (Settings › Vault), the Secure Form, or Atlas at a sign-up.
type LoginCreator = Literal["user", "secure_form", "generated"]
type LoginPart = Literal["username", "password", "totp"]

# The longest a line of a contact may be, and how many of each list one entry keeps.
_LINE = 300
_MOST = 10

_LABEL = (
    "Who or what this entry is for, as the user calls it: 'Me', 'Home', 'Work', 'Mom', "
    "'Mom – lake house'."
)
_HINT = (
    "The 'When to use' line: when this entry is the one to use (e.g. 'Gifts and flowers'). "
    "Change it only when the user asks."
)
_NICKNAME = "A short name the user gives the entry."
_LIST = "The whole list as it should be saved, one item each."

# A saved detail shorter than this, squeezed, is too short to find reliably inside other words.
_SHORTEST_FOUND = 6


def _line(value: object) -> object:
    return " ".join(value.split()) if isinstance(value, str) else value


def _lines(value: object) -> object:
    if not isinstance(value, list):
        return value
    kept: list[object] = []
    for item in cast(list[object], value):
        tidied = _line(item)
        if tidied and tidied not in kept:
            kept.append(tidied)
    return kept


_Lines = Annotated[list[Annotated[str, Field(max_length=_LINE)]], Field(max_length=_MOST)]


class ContactDetails(BaseModel):
    """A contact entry as it is saved: its label, and at least one of a name, an address, a phone
    or an email. Spaces are collapsed; blank and repeated list items are dropped."""

    model_config = ConfigDict(extra="forbid")

    label: Annotated[str, Field(min_length=1, max_length=80, description=_LABEL)]
    name: Annotated[str, Field(max_length=200, description="The person's or place's name.")] = ""
    addresses: Annotated[_Lines, Field(description="Postal addresses, each on one line.")] = []
    phones: Annotated[_Lines, Field(description="Phone numbers, with country code if given.")] = []
    emails: Annotated[_Lines, Field(description="Email addresses.")] = []
    hint: Annotated[str, Field(max_length=_LINE, description=_HINT)] = ""
    nickname: Annotated[str, Field(max_length=80, description=_NICKNAME)] = ""

    @field_validator("label", "name", "hint", "nickname", mode="before")
    @classmethod
    def tidy_line(cls, value: object) -> object:
        return _line(value)

    @field_validator("addresses", "phones", "emails", mode="before")
    @classmethod
    def tidy_lines(cls, value: object) -> object:
        return _lines(value)

    @model_validator(mode="after")
    def _holds_a_detail(self) -> Self:
        if not (self.name or self.addresses or self.phones or self.emails):
            raise ValueError("A contact entry needs a name, an address, a phone or an email.")
        return self

    def details(self) -> list[str]:
        """The addresses, phones and emails it holds."""
        return [*self.addresses, *self.phones, *self.emails]


class ContactChange(BaseModel):
    """Only what changes in a saved contact entry. A blank or missing field keeps the saved value,
    so a change never clears one; a list given replaces the saved list."""

    model_config = ConfigDict(extra="forbid")

    label: Annotated[str | None, Field(max_length=80, description=_LABEL)] = None
    name: Annotated[str | None, Field(max_length=200)] = None
    addresses: Annotated[_Lines | None, Field(description=_LIST)] = None
    phones: Annotated[_Lines | None, Field(description=_LIST)] = None
    emails: Annotated[_Lines | None, Field(description=_LIST)] = None
    hint: Annotated[str | None, Field(max_length=_LINE, description=_HINT)] = None
    nickname: Annotated[str | None, Field(max_length=80, description=_NICKNAME)] = None

    @field_validator("label", "name", "hint", "nickname", mode="before")
    @classmethod
    def tidy_line(cls, value: object) -> object:
        return _line(value)

    @field_validator("addresses", "phones", "emails", mode="before")
    @classmethod
    def tidy_lines(cls, value: object) -> object:
        return _lines(value)

    def applied_to(self, saved: ContactDetails) -> ContactDetails:
        """The saved details with every field this change fills in replaced."""
        given = {name: value for name, value in self.model_dump().items() if value}
        return ContactDetails.model_validate({**saved.model_dump(), **given})


def _sites(value: object) -> object:
    if not isinstance(value, list):
        return value
    kept: list[object] = []
    for item in cast(list[object], value):
        if not isinstance(item, str) or not item.strip():
            continue
        origin = site_origin(item)
        if not origin:
            raise ValueError(f"{item.strip()!r} isn't a website, such as https://example.com.")
        if origin not in kept:
            kept.append(origin)
    return kept


_SITES = "The websites this login signs in to, each as its origin (https://app.example.com)."


class LoginDetails(BaseModel):
    """A login as it is saved: the sites it signs in to, its username and password, and who made
    it. The password is a SecretStr, so no text form of a login shows it; only the store reads
    it, to seal it and to fill a page."""

    model_config = ConfigDict(extra="forbid")

    sites: Annotated[list[str], Field(min_length=1, max_length=_MOST, description=_SITES)]
    username: Annotated[str, Field(min_length=1, max_length=320)]
    password: Annotated[SecretStr, Field(min_length=1, max_length=4096)]
    totp_secret: Annotated[SecretStr, Field(min_length=1, max_length=1024)] | None = None
    nickname: Annotated[str, Field(max_length=80, description=_NICKNAME)] = ""
    hint: Annotated[str, Field(max_length=_LINE, description=_HINT)] = ""
    created_by: LoginCreator = "user"

    @field_validator("sites", mode="before")
    @classmethod
    def tidy_sites(cls, value: object) -> object:
        return _sites(value)

    @field_validator("totp_secret", mode="before")
    @classmethod
    def tidy_totp(cls, value: object) -> object:
        if value is None:
            return None
        raw = value.get_secret_value() if isinstance(value, SecretStr) else value
        if not isinstance(raw, str):
            return value
        if not raw.strip():
            return None
        return normalize_totp_secret(raw)

    @field_validator("username", "nickname", "hint", mode="before")
    @classmethod
    def tidy_line(cls, value: object) -> object:
        return _line(value)

    def sealed_form(self) -> dict[str, object]:
        """The login with its secrets written out: what the store seals, and nothing else."""
        data: dict[str, object] = {
            **self.model_dump(exclude={"totp_secret"}),
            "password": self.password.get_secret_value(),
        }
        if self.totp_secret is not None:
            data["totp_secret"] = self.totp_secret.get_secret_value()
        return data

    def value_of(self, part: LoginPart, *, now: float | None = None) -> str:
        """The username, password, or current TOTP code, for a fill."""
        if part == "username":
            return self.username
        if part == "totp":
            if self.totp_secret is None or now is None:
                raise LookupError("This login has no authenticator key.")
            return totp_code(self.totp_secret.get_secret_value(), now=now)[0]
        return self.password.get_secret_value()


_CARD_DIGITS = re.compile(r"[^\d]")


def _normalize_card_number(raw: str) -> str:
    """Strip whitespace and dashes from a payment card number."""
    return _CARD_DIGITS.sub("", raw)


def _luhn_valid(digits: str) -> bool:
    """True when `digits` has 12 to 19 ASCII digits and passes Luhn check."""
    if not (12 <= len(digits) <= 19 and digits.isascii() and digits.isdigit()):
        return False
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        val = int(ch)
        if idx % 2 == 1:
            val *= 2
            if val > 9:
                val -= 9
        total += val
    return total % 10 == 0


_CARD_BRAND_RANGES: tuple[tuple[int, int, CardBrand], ...] = (
    (4, 4, "Visa"),
    (51, 55, "Mastercard"),
    (2221, 2720, "Mastercard"),
    (34, 34, "American Express"),
    (37, 37, "American Express"),
    (6011, 6011, "Discover"),
    (65, 65, "Discover"),
    (644, 649, "Discover"),
    (3528, 3589, "JCB"),
    (36, 36, "Diners Club"),
    (38, 39, "Diners Club"),
    (300, 305, "Diners Club"),
    (62, 62, "UnionPay"),
)


def _detect_card_brand(digits: str) -> CardBrand:
    """Infer standard card network from the primary account number prefix."""
    for low, high, brand in _CARD_BRAND_RANGES:
        width = len(str(low))
        if len(digits) >= width and low <= int(digits[:width]) <= high:
            return brand
    return "Card"


class PaymentCardDetails(BaseModel):
    """Sealed payment card stored in the Vault; PAN and CVC are SecretStr only."""

    model_config = ConfigDict(extra="forbid")

    number: Annotated[SecretStr, Field(min_length=12, max_length=30)]
    cvc: Annotated[SecretStr, Field(min_length=3, max_length=4)]
    expiry_month: Annotated[int, Field(ge=1, le=12)]
    expiry_year: Annotated[int, Field(ge=2024, le=2100)]
    cardholder_name: Annotated[str, Field(min_length=1, max_length=160)]
    billing_postal_code: Annotated[str, Field(max_length=32)] = ""
    billing_country: Annotated[str, Field(min_length=2, max_length=2)] = "US"
    wallet_kind: WalletKind = "card"
    nickname: Annotated[str, Field(max_length=80, description=_NICKNAME)] = ""
    hint: Annotated[str, Field(max_length=_LINE, description=_HINT)] = ""

    @field_validator("number", mode="before")
    @classmethod
    def _validate_number(cls, value: object) -> object:
        raw = value.get_secret_value() if isinstance(value, SecretStr) else value
        if not isinstance(raw, str):
            return value
        digits = _normalize_card_number(raw)
        if not _luhn_valid(digits):
            raise ValueError("Enter a valid payment card number.")
        return digits

    @field_validator("cvc", mode="before")
    @classmethod
    def _validate_cvc(cls, value: object) -> object:
        raw = value.get_secret_value() if isinstance(value, SecretStr) else value
        if not isinstance(raw, str):
            return value
        cleaned = _CARD_DIGITS.sub("", raw)
        if not (3 <= len(cleaned) <= 4):
            raise ValueError("Security code must be 3 or 4 digits.")
        return cleaned

    @field_validator("cardholder_name", "billing_postal_code", "nickname", "hint", mode="before")
    @classmethod
    def tidy_card_line(cls, value: object) -> object:
        return _line(value)

    @field_validator("billing_country", mode="before")
    @classmethod
    def tidy_country(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @property
    def brand(self) -> CardBrand:
        return _detect_card_brand(self.number.get_secret_value())

    @property
    def last4(self) -> str:
        return self.number.get_secret_value()[-4:]

    @property
    def password(self) -> SecretStr:
        """Expose primary card number so memory refusal blocks saving card numbers."""
        return self.number

    def display_label(self) -> str:
        """Non-secret label shown on checkout cards and wallet pickers."""
        base = self.nickname or f"{self.brand} ending {self.last4}"
        return f"Shop Pay ({base})" if self.wallet_kind == "shop_pay" else base

    def sealed_form(self) -> dict[str, object]:
        """Plain dict for AES-256-GCM sealing inside vault_entries."""
        return {
            **self.model_dump(exclude={"number", "cvc"}),
            "number": self.number.get_secret_value(),
            "cvc": self.cvc.get_secret_value(),
        }


class PaymentCardChange(BaseModel):
    """Editable metadata fields for a saved payment card (never number or CVC)."""

    model_config = ConfigDict(extra="forbid")

    nickname: Annotated[str | None, Field(max_length=80, description=_NICKNAME)] = None
    hint: Annotated[str | None, Field(max_length=_LINE, description=_HINT)] = None

    @field_validator("hint", "nickname", mode="before")
    @classmethod
    def tidy_line(cls, value: object) -> object:
        return _line(value)

    def applied_to(self, saved: PaymentCardDetails) -> PaymentCardDetails:
        given = {name: value for name in ("nickname", "hint") if (value := getattr(self, name))}
        return saved.model_copy(update=given)


_RULES = (
    "The sign-up page's password rules, read off its 'Password rules' text; leave out what it "
    "doesn't say."
)


class NewLogin(BaseModel):
    """A login for a sign-up where the user lets Atlas pick the password: the Vault generates the
    password to the page's rules, and no one types or sees it."""

    model_config = ConfigDict(extra="forbid")

    site: Annotated[
        str,
        Field(
            min_length=1,
            max_length=300,
            description="The sign-up page's address, from the address bar.",
        ),
    ]
    username: Annotated[
        str,
        Field(
            min_length=1,
            max_length=320,
            description="The username or email the account is made with.",
        ),
    ]
    password_rules: Annotated[PasswordRules, Field(description=_RULES)] = PasswordRules()
    nickname: Annotated[str, Field(max_length=80, description=_NICKNAME)] = ""
    hint: Annotated[str, Field(max_length=_LINE, description=_HINT)] = ""

    @field_validator("site")
    @classmethod
    def _origin(cls, value: str) -> str:
        origin = site_origin(value)
        if not origin:
            raise ValueError(f"{value.strip()!r} isn't a website, such as https://example.com.")
        return origin

    @field_validator("username", "nickname", "hint", mode="before")
    @classmethod
    def tidy_line(cls, value: object) -> object:
        return _line(value)


class NewPassword(BaseModel):
    """A new generated password for a sign-up login the page rejected before the account existed."""

    model_config = ConfigDict(extra="forbid")

    rejected_before_account_existed: Annotated[
        Literal[True],
        Field(
            description="true: the sign-up page refused the password and the account doesn't "
            "exist yet. If you aren't sure, don't call this: ask the user."
        ),
    ]
    page_said: Annotated[
        str,
        Field(min_length=1, max_length=300, description="The page's words refusing the password."),
    ]
    password_rules: Annotated[PasswordRules, Field(description=_RULES)] = PasswordRules()


class LoginChange(BaseModel):
    """Only what the model may change in a saved login: its nickname and its "When to use" hint;
    that a sign-up with a generated password went through (`signed_up`); and, while it hasn't, a
    new generated password the page rejected the first for (`new_password`); and that a sign-in
    with a password typed into a Secure Form in this chat worked (`signed_in`), which makes it
    the saved one. Its password, username and sites otherwise change only in Settings ›
    Vault."""

    model_config = ConfigDict(extra="forbid")

    nickname: Annotated[str | None, Field(max_length=80, description=_NICKNAME)] = None
    hint: Annotated[str | None, Field(max_length=_LINE, description=_HINT)] = None
    signed_up: Annotated[
        Literal[True] | None,
        Field(
            description="true once the page shows the account was made with this login's "
            "generated password."
        ),
    ] = None
    new_password: NewPassword | None = None
    signed_in: Annotated[
        Literal[True] | None,
        Field(
            description="true once the page shows the user signed in with the password typed "
            "into a Secure Form in this chat for this login, which then replaces the saved one."
        ),
    ] = None

    @field_validator("hint", "nickname", mode="before")
    @classmethod
    def tidy_line(cls, value: object) -> object:
        return _line(value)

    def applied_to(self, saved: LoginDetails) -> LoginDetails:
        """The saved login with the nickname and hint this change fills in replaced."""
        given = {name: value for name in ("nickname", "hint") if (value := getattr(self, name))}
        return saved.model_copy(update=given)


# A fill reference: "vault.<entry id>.username", ".password", or ".totp".
_REFERENCE = re.compile(r"vault\.([0-9a-f]{16})\.(username|password|totp)")


def fill_reference(entry_id: str, part: LoginPart) -> str:
    """The name that stands for a login's username or password where the model writes a value:
    stable for the entry, and nothing of the value itself."""
    return f"vault.{entry_id}.{part}"


def read_fill_reference(reference: str) -> tuple[str, LoginPart] | None:
    """The entry id and part a fill reference names, or None for any other text."""
    found = _REFERENCE.fullmatch(reference.strip())
    if found is None:
        return None
    return found.group(1), cast(LoginPart, found.group(2))


# What a login's password, username, sites and 2FA key are changed by: the user alone, in Settings.
SETTINGS_ONLY = frozenset({"password", "username", "sites", "totp_secret"})
# What a payment card's PAN, CVC, expiry, cardholder, billing info and wallet kind are changed by:
# the user alone, in Settings.
CARD_SETTINGS_ONLY = frozenset(
    {
        "number",
        "cvc",
        "expiry_month",
        "expiry_year",
        "cardholder_name",
        "billing_postal_code",
        "billing_country",
        "wallet_kind",
    }
)


class VaultListArguments(BaseModel):
    """`ListVaultEntries` takes nothing: it lists every entry."""

    model_config = ConfigDict(extra="forbid")


class VaultSaveArguments(BaseModel):
    """`SaveVaultEntry`: a new contact entry, or a sign-up's login with a generated password."""

    model_config = ConfigDict(extra="forbid")

    kind: Annotated[
        VaultKind,
        Field(description="'contact', or 'login' for a sign-up where Atlas picks the password."),
    ]
    details: Annotated[
        ContactDetails | NewLogin,
        Field(
            union_mode="left_to_right",
            description="Required. A contact's label, name, addresses, phones and emails;"
            " or a sign-up login's page address, username and password rules.",
        ),
    ]

    @model_validator(mode="after")
    def _by_kind(self) -> Self:
        if self.kind == "payment_card":
            raise ValueError("Only the user adds payment cards, in Settings › Vault.")
        if (self.kind == "login") != isinstance(self.details, NewLogin):
            raise ValueError(
                "A contact's details are its label and contact fields; a login's are its site, "
                "username and the page's password rules."
            )
        return self


class VaultUpdateArguments(BaseModel):
    """`EditVaultEntry`: only what changes in a saved entry, by its id from ListVaultEntries: a
    contact's fields, or a login/payment card's nickname and hint."""

    model_config = ConfigDict(extra="forbid")

    kind: Annotated[VaultKind, Field(description="The entry's kind, as ListVaultEntries shows it.")]
    id: Annotated[str, Field(min_length=1, description="The entry's id, from ListVaultEntries.")]
    details: Annotated[
        ContactChange | LoginChange | PaymentCardChange,
        Field(
            union_mode="left_to_right",
            description="Required. Only what changes; blank fields keep the saved values.",
        ),
    ]

    @model_validator(mode="after")
    def _by_kind(self) -> Self:
        if self.kind == "login" and isinstance(self.details, ContactChange):
            given = self.details.model_dump(exclude_none=True)
            if set(given) - {"nickname", "hint"}:
                raise ValueError("A login's details here are its nickname and hint only.")
            self.details = LoginChange.model_validate(given)
        if self.kind == "payment_card" and isinstance(self.details, (ContactChange, LoginChange)):
            given = self.details.model_dump(exclude_none=True)
            if set(given) - {"nickname", "hint"}:
                raise ValueError("A payment card's details here are its nickname and hint only.")
            self.details = PaymentCardChange.model_validate(given)
        if (
            self.kind == "contact"
            and isinstance(self.details, LoginChange)
            and (self.details.signed_up or self.details.new_password or self.details.signed_in)
        ):
            raise ValueError("signed_up, new_password and signed_in are a login's only.")
        return self


class VaultDeleteArguments(BaseModel):
    """`DeleteVaultEntry`: a contact entry, by its kind and id from ListVaultEntries. Its kind is
    named so the call alone says it removes a contact, which waits on the user's card."""

    model_config = ConfigDict(extra="forbid")

    kind: Annotated[VaultKind, Field(description="The entry's kind, as ListVaultEntries shows it.")]
    id: Annotated[str, Field(min_length=1, description="The entry's id, from ListVaultEntries.")]


def holds_saved_detail(text: str, saved: list[str]) -> bool:
    """Whether `text` holds any of the `saved` details (as `store.vault.saved_details` gives them),
    ignoring case, spaces and punctuation."""
    squeezed = _squeezed(text)
    return any(
        len(detail) >= _SHORTEST_FOUND and detail in squeezed for detail in map(_squeezed, saved)
    )


def _squeezed(text: str) -> str:
    return "".join(character for character in text.lower() if character.isalnum())
