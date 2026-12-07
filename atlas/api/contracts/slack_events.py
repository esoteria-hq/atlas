"""External Slack message envelopes and strict Atlas callback acknowledgements."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SlackMessageData(BaseModel):
    model_config = ConfigDict(extra="ignore")
    ts: str = Field(max_length=40)
    thread_ts: str | None = Field(default=None, max_length=40)
    user: str | None = Field(default=None, max_length=100)
    text: str | None = None


class SlackMessageEvent(BaseModel):
    model_config = ConfigDict(extra="ignore")
    type: Literal["message"]
    channel: str = Field(min_length=1, max_length=100)
    subtype: str | None = Field(default=None, max_length=100)
    ts: str | None = Field(default=None, max_length=40)
    thread_ts: str | None = Field(default=None, max_length=40)
    event_ts: str | None = Field(default=None, max_length=40)
    deleted_ts: str | None = Field(default=None, max_length=40)
    user: str | None = Field(
        default=None,
        max_length=100,
        description=(
            "Who wrote it: Slack's member id, top level for a new message, under "
            "`message` for an edit."
        ),
    )
    message: SlackMessageData | None = None
    previous_message: SlackMessageData | None = None
    text: str | None = None

    def message_timestamp(self) -> str | None:
        """The changed message's timestamp, including edits and deletions."""
        nested = self.message or self.previous_message
        return nested.ts if nested else self.deleted_ts or self.ts

    def words(self) -> str:
        """What the changed message says as Slack sent it ("" for a deletion): a preview, read
        again from Slack before any run judges it."""
        return (self.message.text if self.message else self.text) or ""

    def root_timestamp(self) -> str | None:
        nested = self.message or self.previous_message
        return (
            (nested.thread_ts or nested.ts)
            if nested
            else self.thread_ts or self.ts or self.deleted_ts
        )


type SlackMembershipChange = Literal[
    "member_joined_channel", "member_left_channel", "channel_left", "group_left", "im_created"
]


class SlackMembershipEvent(BaseModel):
    """The user joined or left a conversation, or opened a DM: their routing follows."""

    model_config = ConfigDict(extra="ignore")
    type: SlackMembershipChange
    user: str | None = Field(default=None, max_length=100)


class SlackAuthorization(BaseModel):
    """One installation the event is delivered for: its workspace and member."""

    model_config = ConfigDict(extra="ignore")
    team_id: str | None = Field(default=None, max_length=100)
    user_id: str | None = Field(default=None, max_length=100)


type SlackEnvelopeType = Literal["url_verification", "event_callback"]
type SlackEvent = SlackMessageEvent | SlackMembershipEvent


class SlackEnvelope(BaseModel):
    model_config = ConfigDict(extra="ignore")
    type: SlackEnvelopeType
    team_id: str | None = Field(
        default=None,
        max_length=100,
        description=(
            "The workspace where the event happened: another company's in a Slack Connect channel."
        ),
    )
    authorizations: list[SlackAuthorization] = Field(
        default_factory=list[SlackAuthorization], max_length=100
    )
    event_id: str | None = Field(default=None, max_length=200)
    api_app_id: str | None = Field(default=None, max_length=100)
    event: SlackEvent | None = None
    challenge: str | None = Field(default=None, max_length=2000)

    def names_workspace(self, workspace_id: str) -> bool:
        """The event happened there, or Slack delivers it for that workspace's installation."""
        return self.team_id == workspace_id or any(
            found.team_id == workspace_id for found in self.authorizations
        )

    def delivered_for(self, workspace_id: str, user_id: str) -> bool:
        """Slack says this event is delivered for that member of that workspace."""
        return bool(user_id) and any(
            (found.team_id, found.user_id) == (workspace_id, user_id)
            for found in self.authorizations
        )


class SlackChallenge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    challenge: str


class SlackEventReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accepted: bool
    duplicate: bool
