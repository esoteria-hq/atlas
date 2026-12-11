"""The Secure Form on the wire: a run asks the user to type private
values that go straight into fields on its cloud computer's page. The card shows each field
(password inputs for secrets), Submit, Dismiss and Do it on the screen. Values travel only on
`secure_form.submit`, which the engine never stores, logs or answers back; the card shows only
what was asked and how each field went. A login form offers Save to Vault (the default) or Use
once, and says which the user chose once filled."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from atlas.api.contracts.request_keys import Keyed

# waiting: shown with its fields, Submit, Dismiss and Do it on the screen. filled: the user
# submitted it and Atlas filled the page (`receipt`). uncertain: dispatch began, but no receipt
# settled the form, so Submit is blocked and Screen or Dismiss remains. declined: Dismiss.
# on_screen: the user chose to do it on the Screen. ended: the work it was asked for ended before
# the user answered.
type SecureFormState = Literal["waiting", "uncertain", "filled", "declined", "on_screen", "ended"]
type SecureFormFieldStatus = Literal["filled", "refused", "missing"]
# A login the user typed: kept in the Vault, or used for this fill only.
type SecureFormSaving = Literal["vault", "once"]
# What a field holds: a username, password, one-time code, card number, expiry, security code,
# another secret, or a plain value. Every kind but username and plain is shown hidden. The same
# words as `secure_form_fields.FieldKind`, written out so the desktop's type has this name.
type SecureFormFieldKind = Literal[
    "username",
    "password",
    "otp",
    "card_number",
    "expiry",
    "security_code",
    "other_secret",
    "plain",
]


class SecureFormField(BaseModel):
    """One field the user types: its id, label, kind, whether it is shown hidden, and any
    optional pre-filled value for a non-secret field."""

    model_config = ConfigDict(extra="forbid")
    id: str
    label: str
    kind: SecureFormFieldKind
    secret: bool
    default_value: str | None = None


class SecureFormOutcome(BaseModel):
    """How one field's fill went, in the cloud computer's words; never its value."""

    model_config = ConfigDict(extra="forbid")
    id: str
    status: SecureFormFieldStatus
    detail: str = ""


class SecureForm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    session_id: str
    tool_call_id: str = Field(
        description=(
            "The request_user_form step that asked, so a chat's card sits under that reply."
        )
    )
    task_id: str | None
    origin: str = Field(
        description=(
            "The page's origin, as its address bar has it, and the card's title (\"Sign in "
            'to GitHub").'
        )
    )
    reason: str
    fields: list[SecureFormField]
    login: bool = Field(description="A username and password for signing in.")
    savable: bool = Field(
        default=False,
        description=(
            "The card offers Save to Vault or Use once: a login form with a username and "
            "a password, while the Vault can be opened."
        ),
    )
    saved: SecureFormSaving | None = Field(
        default=None,
        description=(
            "What the user chose for a filled login form; null for any other form, or one "
            "not filled."
        ),
    )
    password_rules: str = Field(
        default="",
        description=(
            "The page's password rules, word for word, shown so a password the user picks is taken."
        ),
    )
    submit_after_fill: bool = Field(
        description="Enter is pressed once a one-field code landed; the card says it will submit."
    )
    code_only: bool = Field(
        description=(
            "A form for a one-time code alone, which the card shows with no explanation line."
        )
    )
    state: SecureFormState
    asked_at: float
    settled_at: float | None = None
    receipt: list[SecureFormOutcome] = Field(default_factory=list[SecureFormOutcome])
    submitted: bool = False


class SecureFormPayload(BaseModel):
    """Atlas asked for a Secure Form (right after its RequestUserForm step's tool.complete),
    or the form settled: filled, declined, done on the screen, or its work ended."""

    model_config = ConfigDict(extra="forbid")
    form: SecureForm


class SecureFormListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str


class SecureFormListResult(BaseModel):
    """Oldest first."""

    model_config = ConfigDict(extra="forbid")
    forms: list[SecureForm]


class SecureFormParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    form_id: str


class SecureFormSubmitParams(Keyed):
    """The user's values by field id, one for every field, and whether a login is kept.

    `saving` counts only on a form that offers it (`savable`): Save to Vault or Use once."""

    model_config = ConfigDict(extra="forbid")
    form_id: str
    values: dict[str, SecretStr]
    saving: SecureFormSaving = "vault"


class SecureFormResult(BaseModel):
    """The form as the user's answer left it."""

    model_config = ConfigDict(extra="forbid")
    form: SecureForm
