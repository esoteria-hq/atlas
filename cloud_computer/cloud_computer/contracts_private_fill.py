"""The private fill's request and receipt: values the engine holds in memory (a saved password,
a code the user typed into a Secure Form) go into a page's fields, and only a receipt per field
comes back. Each value is a SecretStr, so no text form of the request shows it, and each names
its kind, the Secure Form's own (docs/specs/2026-10-29-cloud-computer.md, The Secure Form): the
service types a password only into a password field, and no other secret into a search box or a
text area, whose words a page shows or sends on. Its preflight checks the same targets on the live
page before a Secure Form is shown, with no values at all."""

from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator

from cloud_computer.contracts_base import BrowserRequest
from cloud_computer.contracts_base import Contract as _Contract


class FillTarget(_Contract):
    """The field a value goes in: a snapshot's numbered element (`ref`), a CSS `selector`, or
    the words of its visible `label` (its label, aria-label or placeholder). Exactly one."""

    ref: int | None = Field(default=None, strict=True, ge=1, le=2**53 - 1)
    selector: str | None = Field(default=None, min_length=1, max_length=500)
    label: str | None = Field(default=None, min_length=1, max_length=200)

    @model_validator(mode="after")
    def _one(self) -> Self:
        if sum(each is not None for each in (self.ref, self.selector, self.label)) != 1:
            raise ValueError("Name the field one way: ref, selector or label.")
        return self


type FieldKind = Literal[
    "username",
    "password",
    "otp",
    "card_number",
    "expiry",
    "security_code",
    "other_secret",
    "plain",
]


# The kinds that are secret: the Secure Form shows them hidden, and a page showing one of them
# anywhere stays protected.
SECRET_KINDS: frozenset[FieldKind] = frozenset(
    {"password", "otp", "card_number", "security_code", "other_secret"}
)


class PrivateField(_Contract):
    id: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")
    target: FillTarget
    kind: FieldKind
    value: SecretStr = Field(min_length=1, max_length=4096)


class PrivateFillRequest(BrowserRequest):
    """Type each field's value into its target on the page in front, which must be on `origin`.
    Nothing is clicked, unless `submit_after_fill` asks for Enter in a single one-time code's
    one-line field: a lone password or security code pressed in would submit a form half made."""

    origin: str = Field(max_length=300)
    fields: list[PrivateField] = Field(min_length=1, max_length=20)
    submit_after_fill: bool = False

    @field_validator("origin")
    @classmethod
    def _origin(cls, value: str) -> str:
        return origin_of(value) or _refuse("must be a web origin, such as https://example.com")

    @model_validator(mode="after")
    def _fields(self) -> Self:
        if len({field.id for field in self.fields}) != len(self.fields):
            raise ValueError("Each field needs its own id.")
        if self.submit_after_fill and [field.kind for field in self.fields] != ["otp"]:
            raise ValueError("submit_after_fill submits a single one-time code only.")
        return self


class PrivateTarget(_Contract):
    id: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")
    target: FillTarget
    kind: FieldKind


class PrivatePreflightRequest(BrowserRequest):
    """Check that each field's target can be found and typed in on the page in front, which must
    be on `origin`; nothing is typed."""

    origin: str = Field(max_length=300)
    fields: list[PrivateTarget] = Field(min_length=1, max_length=20)

    @field_validator("origin")
    @classmethod
    def _origin(cls, value: str) -> str:
        return origin_of(value) or _refuse("must be a web origin, such as https://example.com")

    @model_validator(mode="after")
    def _fields(self) -> Self:
        if len({field.id for field in self.fields}) != len(self.fields):
            raise ValueError("Each field needs its own id.")
        return self


type FillReason = Literal[
    "closed_shadow_root",
    "other_site_frame",
    "not_a_field",
    "not_a_password_field",
    "not_for_secrets",
    "one_line",
    "not_taken",
    "left_site",
]


class FieldReceipt(_Contract):
    """How one field went: filled; refused, with the `reason` and fixed `detail` words; or
    missing from the page. It never holds the value."""

    id: str
    status: Literal["filled", "refused", "missing"]
    reason: FillReason | None = None
    detail: str = ""


class PrivateFillReceipt(_Contract):
    fields: list[FieldReceipt]
    submitted: bool = False


class FieldCheck(_Contract):
    """Whether one field can be filled: reachable; refused, with the `reason` and fixed `detail`
    words a fill would give; or missing from the page. `one_line`: a reachable field holds one
    line (an input, not a text area), so Enter in it can submit its form."""

    id: str
    status: Literal["reachable", "refused", "missing"]
    reason: FillReason | None = None
    detail: str = ""
    one_line: bool = False


class PrivatePreflight(_Contract):
    fields: list[FieldCheck]


def origin_of(address: str) -> str:
    """`address`'s web origin (scheme, host, and a port other than the scheme's own), or ""."""
    try:
        parts = urlsplit(address.strip())
        port = parts.port
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username:
        return ""
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        return ""
    default = {"http": 80, "https": 443}[parts.scheme]
    return f"{parts.scheme}://{parts.hostname}" + (
        f":{port}" if port not in (None, default) else ""
    )


def page_origin(url: str) -> str:
    """The web origin of the page at `url`, or "" for a page with none (about:blank)."""
    parts = urlsplit(url)
    return origin_of(f"{parts.scheme}://{parts.netloc}")


def _refuse(why: str) -> str:
    raise ValueError(why)
