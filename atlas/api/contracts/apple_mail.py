"""Mail.app on the user's Mac over the device line (`apple_mail`; `desktop/src/main/apple-mail/`),
read and drafted there: every account set up in Mail.app (iCloud,
IMAP, Exchange), searched and read without marking anything read, and drafts saved, never sent."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Body = Annotated[str, Field(max_length=100_000)]


class MailAccountsParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MailAccount(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    addresses: list[str]
    enabled: bool


class MailAccountsResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accounts: list[MailAccount]


class MailSearchParams(BaseModel):
    """Messages received in the last `days`, newest first, in every account's inbox (or the
    mailbox named `mailbox`), whose subject or sender holds `query` (any case; none: all), only
    unread ones with `unread_only`. Nothing is marked read."""

    model_config = ConfigDict(extra="forbid")

    query: str | None
    mailbox: str | None
    unread_only: bool
    days: Annotated[int, Field(ge=1, le=365)]
    limit: Annotated[int, Field(ge=1, le=50)]


class MailSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(
        description=(
            "Where it is, for mail.read and mail.draft: its account, mailbox and Mail's id for it."
        )
    )
    subject: str
    sender: str
    received: str = Field(description="When it came, ISO 8601 in UTC.")
    mailbox: str
    account: str
    read: bool
    snippet: str = Field(description="Its first words.")


class MailSearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[MailSummary]
    more: bool


class MailReadParams(BaseModel):
    """One message's words by its id from a search, at most `max_chars` of them."""

    model_config = ConfigDict(extra="forbid")

    id: Annotated[str, Field(min_length=1)]
    max_chars: Annotated[int, Field(ge=100, le=100_000)]


class MailMessage(MailSummary):
    to: list[str]
    cc: list[str]
    body: str
    truncated: bool = Field(description="The body went past `max_chars` and was cut there.")


class MailReadResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: MailMessage


class MailDraftParams(BaseModel):
    """A draft saved in Mail.app's Drafts, never sent: a reply to the message `reply_to` (its id
    from a search) or a new message to `to` and `cc`, from `sender` (one of an account's
    addresses; none: Mail's default)."""

    model_config = ConfigDict(extra="forbid")

    reply_to: str | None
    to: list[str]
    cc: list[str]
    subject: str | None
    body: Body
    sender: str | None


class MailDraftResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    saved: bool = Field(
        description=(
            "It was found in Drafts after saving; false when Mail took it but it didn't show there."
        )
    )
    subject: str
    account: str
