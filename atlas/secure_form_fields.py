"""The Secure Form's request: the fields a run asks the user to type, each
with its kind and the field on the cloud computer's page it goes in, the page's origin, the reason,
and whether a one-field one-time code submits once filled. A leaf, so the tool
(`tools.secure_form`), the store and the wire contracts (`api/contracts/secure_forms.py`) share one
shape (docs/specs/2026-10-29-cloud-computer.md, The Secure Form)."""

from collections.abc import Sequence
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from atlas.web_origins import web_origin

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

# The kinds that are secret whatever the request says: the card shows them hidden.
SECRET_KINDS: frozenset[FieldKind] = frozenset(
    {"password", "otp", "card_number", "security_code", "other_secret"}
)


class FormTarget(BaseModel):
    """The field on the page: a snapshot's numbered element (`ref`), a CSS `selector`, or the
    words of its visible `label`. Exactly one."""

    model_config = ConfigDict(extra="forbid")

    ref: Annotated[
        int | None, Field(ge=1, description="The field's number from the page, the N in [N].")
    ] = None
    selector: Annotated[
        str | None,
        Field(
            min_length=1,
            max_length=500,
            description="A CSS selector; '>>>' re-roots inside a shadow host.",
        ),
    ] = None
    label: Annotated[
        str | None,
        Field(
            min_length=1,
            max_length=200,
            description="The words of its label, aria-label or placeholder.",
        ),
    ] = None

    @model_validator(mode="after")
    def _one(self) -> Self:
        if sum(each is not None for each in (self.ref, self.selector, self.label)) != 1:
            raise ValueError("Name each field one way: ref, selector or label.")
        return self


class FormField(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Annotated[
        str,
        Field(
            pattern=r"^[A-Za-z0-9_.-]{1,64}$",
            description="Your name for the field, such as password; the receipt uses it.",
        ),
    ]
    label: Annotated[
        str,
        Field(min_length=1, max_length=120, description="What the card calls it: 'Password'."),
    ]
    kind: FieldKind
    secret: Annotated[
        bool,
        Field(
            description="Shown hidden as it is typed, and filled and kept as a secret. Passwords, "
            "codes, card numbers, security codes and other secrets always are; a username never "
            "is, so the user can check it."
        ),
    ] = False
    target: FormTarget
    default_value: Annotated[
        str | None,
        Field(
            max_length=1000,
            description="Optional initial value for a non-secret field (such as username or "
            "plain) when you already know it; never allowed on secret fields.",
        ),
    ] = None

    @model_validator(mode="after")
    def _shown_hidden_is_secret(self) -> Self:
        if self.kind == "username":
            self.secret = False
        elif self.kind in SECRET_KINDS:
            self.secret = True
        elif self.secret:
            self.kind = "other_secret"
        if self.secret and self.default_value:
            raise ValueError("Only non-secret fields may carry a default_value.")
        return self


class FormRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fields: Annotated[
        list[FormField],
        Field(
            min_length=1,
            max_length=10,
            description="Each field to fill, with its kind and its target from a fresh snapshot.",
        ),
    ]
    origin: Annotated[
        str,
        Field(
            max_length=300,
            description="The origin in the address bar of the page in front, such as "
            "https://github.com; the top page's even when the fields are in a frame.",
        ),
    ]
    reason: Annotated[
        str,
        Field(
            min_length=1,
            max_length=200,
            description="The card's title, naming the site: 'Sign in to GitHub'.",
        ),
    ]
    login: Annotated[
        bool, Field(description="A username and password for signing in to the site.")
    ] = False
    submit_after_fill: Annotated[
        bool,
        Field(
            description="Press Enter once the code landed: only for a one-time code (kind otp) "
            "alone, one single-line field.",
        ),
    ] = False
    password_rules: Annotated[
        str,
        Field(
            max_length=500,
            description="The page's 'Password rules' text, word for word, when the user picks a "
            "password there; the card shows it so they pick one the page takes.",
        ),
    ] = ""

    @field_validator("origin")
    @classmethod
    def _web_origin(cls, value: str) -> str:
        origin = web_origin(value)
        if not origin:
            raise ValueError("Give the page's origin from the address bar: https://example.com.")
        return origin

    @model_validator(mode="after")
    def _fields(self) -> Self:
        if len({field.id for field in self.fields}) != len(self.fields):
            raise ValueError("Give each field its own id.")
        if self.submit_after_fill and [field.kind for field in self.fields] != ["otp"]:
            raise ValueError(
                "submit_after_fill is for a form of one one-time code (kind otp) only: a lone "
                "password or security code pressed in would submit a form half made."
            )
        return self

    @property
    def code_only(self) -> bool:
        """A form for a one-time code alone, which the card shows with no explanation."""
        return all(field.kind == "otp" for field in self.fields)


def login_parts(fields: Sequence[FormField]) -> tuple[str, list[str]] | None:
    """The id of a login form's one username field and of its password fields (a sign-up's
    confirm-password field too), or None when the form holds no such pair to save."""
    usernames = [field.id for field in fields if field.kind == "username"]
    passwords = [field.id for field in fields if field.kind == "password"]
    return (usernames[0], passwords) if len(usernames) == 1 and passwords else None
