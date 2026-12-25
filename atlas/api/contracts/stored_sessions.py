"""Stored sessions on the WebSocket: list, history, ratings, search, rename, delete; titles."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.approvals import ApprovalCard, CardAbout
from atlas.api.contracts.code_sessions import CodeSessionTeammate
from atlas.api.contracts.computer import ScreenRequestedPayload
from atlas.api.contracts.events import (
    CodeStepDetail,
    JsonValue,
    SentFileView,
    SentMessageType,
)
from atlas.api.contracts.events import Effort as Effort
from atlas.api.contracts.info_cards import InfoCard, InfoCardsShownPayload
from atlas.api.contracts.message_files import MessageFileView
from atlas.api.contracts.request_keys import Keyed
from atlas.api.contracts.teammates import MessageHandoffView
from atlas.work_areas import WorkArea

type ChatMode = Literal["direct", "teammate"]


class SessionListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit: int = Field(default=100, ge=1, le=500)


class CodeSessionBadge(BaseModel):
    """Compact Atlas Code workspace badge shown on an engineering thread in `session.list`."""

    model_config = ConfigDict(extra="forbid")

    workspace: str
    branch: str = ""
    teammate: CodeSessionTeammate | None = None


class _SessionSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    preview: str = Field(description="The first message on one line, shortened.")
    last_activity_at: float = Field(description="Unix seconds.")
    last_reply_at: float | None = Field(
        description=(
            "When Atlas last said something in it, unix seconds: a message it sent, or words it "
            "ended on; null before its first. A step still calling another tool is work under "
            "way, so it never makes the rail mark a chat new."
        )
    )
    chat_mode: ChatMode = Field(
        default="teammate",
        description=(
            "Whether this chat streams replies directly (`direct`) or talks through SendToUser "
            "(`teammate`)."
        ),
    )
    teammate_id: str | None = Field(
        default=None,
        description="The Teammate owning this persistent session; null for non-teammate chats.",
    )


class _SessionModelOverrides(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_override: str | None = Field(
        default=None,
        description="Per-session model override; null to use the profile default.",
    )
    effort_override: Effort | None = Field(
        default=None,
        description="Per-session reasoning effort override; null to use the default.",
    )


class SessionListEntry(_SessionSummary, _SessionModelOverrides):
    """One chat session in the user's list; its title is empty until it is named ("New chat")."""

    area: WorkArea | None = Field(
        default=None, description="The work area it was started from; null for none."
    )
    starter: str | None = Field(
        default=None, description="The starter it was started with (its id); null for none."
    )
    code: CodeSessionBadge | None = Field(
        default=None,
        description="Bound Atlas Code workspace for engineering threads; null for regular chats.",
    )


class SessionListResult(BaseModel):
    """The user's chat sessions, most recently active first."""

    model_config = ConfigDict(extra="forbid")

    sessions: list[SessionListEntry]


class SessionHistoryParams(BaseModel):
    """The whole session, or with `turns` one page of it.

    A page is the newest `turns` of the user's messages before `before` (a message id; the newest
    when null) and the replies after them."""

    model_config = ConfigDict(extra="forbid")

    session_id: str
    turns: int | None = Field(default=None, ge=1, le=500)
    before: int | None = None


# Who an entry of the history is from: the user, or Atlas (its whole reply).
type MessageRole = Literal["rep", "atlas"]


class HistoryText(BaseModel):
    """Words Atlas wrote in a reply."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["text"]
    text: str


class HistoryToolStep(BaseModel):
    """A tool call Atlas made in a reply, and how it went; `ok` is null while it has no result."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["tool"]
    tool_call_id: str
    name: str
    arguments: dict[str, JsonValue]
    doing: str = Field(
        description=(
            "The step in plain words, never the tool's name: while it runs (\"Checking "
            'your calendar") and once it ran ("Checked your calendar"); '
            "`atlas.tools.step_words`."
        )
    )
    did: str
    ok: bool | None
    summary: str
    at: float | None = Field(
        default=None,
        description=(
            "When it finished, or while it has no result when it was called; Unix seconds."
        ),
    )
    info_cards: list[InfoCard] = Field(
        default_factory=list[InfoCard],
        description=(
            "What a `show_info_cards` step that worked showed under the reply; empty for "
            "any other step."
        ),
    )
    output: str = Field(
        default="",
        description="Live streamed output collected while an Atlas Code shell step runs.",
    )
    detail: CodeStepDetail | None = Field(
        default=None,
        description="Structured Atlas Code outcome (diff, exit code, output, advisor review).",
    )


class HistoryCorrection(BaseModel):
    """A message the user sent while Atlas worked on the reply, where the run took it in."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["correction"]
    message_id: int = Field(
        description="The user's message as stored; Atlas reads it from the next model call on."
    )
    text: str
    files: list[MessageFileView] = Field(default_factory=list[MessageFileView])
    reaction: str | None = Field(
        default=None,
        description="The one emoji Atlas reacted to it with (ReactToMessage), null for none.",
    )


class HistoryApproval(BaseModel):
    """An approval card a tool step proposed, right after that step, as it stands now."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["approval"]
    card: ApprovalCard


class HistorySentMessage(BaseModel):
    """A message Atlas sent the user (`message.sent`), where it sent it in the reply."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["message"]
    tool_call_id: str | None
    type: SentMessageType
    content: str
    images: list[SentFileView]
    attachment: SentFileView | None
    voice_memo: bool = Field(
        description=(
            "A voice memo: the words the app speaks when the user plays it "
            "(`voice_memo.audio`), shown as its memo bubble; never with images."
        )
    )
    cards_at: int | None = Field(
        default=None,
        description=(
            "Where in `content` the lines of the info cards it showed start (the lead "
            "before it, which the chat shows with the cards in their place); null for a "
            "message that showed none (docs/adr/2026-11-07-info-cards-show-by-id.md)."
        ),
    )
    coding_jobs: list[str] = Field(
        default_factory=list[str],
        description=(
            "The coding jobs whose cards show under it (SendToUser `coding_jobs`), by id, in order."
        ),
    )


class HistoryInfoCards(InfoCardsShownPayload):
    """The info cards a quiet reply showed, by ShowInfoCards or a message listing their ids."""

    kind: Literal["info_cards"]


class HistoryScreenRequest(ScreenRequestedPayload):
    """The Take over card a quiet reply asked for."""

    kind: Literal["screen_request"]


class HistoryAiChange(BaseModel):
    """Where in a reply another AI took over from the last to answer in the chat: before its part
    `at`. Beside the parts and not one of them, as a desktop of an earlier release draws every part
    it is given."""

    model_config = ConfigDict(extra="forbid")

    at: int
    ai: str = Field(description='As the user knows it: "ChatGPT", "Codex", "your OpenAI key".')
    before: str
    at_its_limit: bool = Field(description="`before` was used up, which is why.")
    until: float | None = Field(description="When its limit resets, if it said (Unix seconds).")


type HistoryPart = (
    HistoryText
    | HistoryToolStep
    | HistoryCorrection
    | HistoryApproval
    | HistorySentMessage
    | HistoryInfoCards
    | HistoryScreenRequest
)

# The user's word on one of Atlas's replies: a thumbs up or a thumbs down. The store's twin is
# `atlas.store.sessions.Rating`: contracts import nothing outside themselves, so the generated
# TypeScript reads them alone.
type ReplyRating = Literal["up", "down"]


class HistoryComeback(BaseModel):
    """What a Comeback came back for, and when Atlas looks at it next.

    The Open item whose due Next check started its turn, by id and in its words, and its next
    check (Unix seconds). `next_check_at` is null once the item is closed, paused or stopped, has
    no check ahead, or a later Comeback of it shows in the chat, whose own next check it is then."""

    model_config = ConfigDict(extra="forbid")

    item_id: str
    item: str
    next_check_at: float | None


class AttachedCard(BaseModel):
    """A result card the user attached to a chat message (Ask Atlas on a card)."""

    model_config = ConfigDict(extra="forbid")

    execution_id: str
    title: str
    about: CardAbout = Field(default_factory=CardAbout)
    summary: str = ""
    your_move: str = ""


class HistoryMessage(BaseModel):
    """One message as the user sees it: what they wrote, or Atlas's whole reply to it.

    A reply's `parts` are its words and tool steps in order, as they streamed, with the user's
    corrections where the run took them in; its `text` is its answer, the last words Atlas
    wrote. `interrupted` marks a reply the user stopped, which ends
    where it was stopped. The user's messages have no parts and are never interrupted.
    `compacted`: compression summarized it (a reply, from its start), so the model no longer reads
    it and the user can't edit it; it stays here to read. `rating`: the user's thumbs on a reply
    (`reply.rate`), null when they gave none; a user message never has one.
    """

    model_config = ConfigDict(extra="forbid")

    id: int
    role: MessageRole
    text: str
    created_at: float = Field(description="Unix seconds.")
    parts: list[HistoryPart]
    interrupted: bool
    compacted: bool
    files: list[MessageFileView] = Field(
        default_factory=list[MessageFileView],
        description="The files the user sent with it; a reply has none.",
    )
    rating: ReplyRating | None = None
    ai_changes: list[HistoryAiChange] = Field(
        default_factory=list[HistoryAiChange],
        exclude_if=lambda changes: not changes,
        description="Where another AI took over in it; left out when none did.",
    )
    call_ids: list[str] = Field(
        default_factory=list[str],
        description=(
            "A reply's tool calls it shows no step for (a chat's run, which talks through "
            "SendToUser), by id: where a Connect card or Secure Form one of them asked "
            "for sits."
        ),
    )
    comeback: HistoryComeback | None = Field(
        default=None,
        description=(
            "A reply a Comeback started, with what it came back for: nobody asked for its "
            "turn, so it is never asked again. Null for any other message."
        ),
    )
    reaction: str | None = Field(
        default=None,
        description=(
            "The user's message: the one emoji Atlas reacted to it with (ReactToMessage), "
            "null for none."
        ),
    )
    card: AttachedCard | None = Field(
        default=None,
        description=(
            "The result card the user attached when sending this message (Ask Atlas on a card); "
            "null for any other message."
        ),
    )
    thoughts: list[str] = Field(
        default_factory=list[str],
        description=(
            "Persisted reasoning summary lines for a direct chat reply; empty for other messages."
        ),
    )
    thought_seconds: float | None = Field(
        default=None,
        description=(
            "Elapsed reasoning duration in seconds for a direct chat reply; null when none."
        ),
    )
    handoff: MessageHandoffView | None = Field(
        default=None,
        description=(
            "Structured bot-to-bot handoff metadata for a Teammate handoff message; null otherwise."
        ),
    )


class NextLook(BaseModel):
    """Where a chat says when Atlas next looks at an Open item, and when.

    The Comeback's reply it shows under (`HistoryMessage.id`) and that time (Unix seconds)."""

    model_config = ConfigDict(extra="forbid")

    reply_id: int
    at: float


class SessionHistoryResult(BaseModel):
    """The session's conversation in order, compressed parts included, or the page asked for.

    `next_looks` are the whole chat's, whichever page holds each reply: a window that keeps the
    earlier pages it read moves them there when it reads the newest again."""

    model_config = ConfigDict(extra="forbid")

    messages: list[HistoryMessage]
    older: int | None = Field(
        default=None,
        description=(
            "The `before` that asks for the page ahead of this one; null when this one "
            "starts the session."
        ),
    )
    next_looks: list[NextLook] = Field(default_factory=list[NextLook])


class SessionRenameParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    title: str = Field(
        max_length=100, pattern=r"\S", description="At least one character that isn't whitespace."
    )


class SessionRenameResult(BaseModel):
    """The user's title as stored: whitespace runs collapsed to one space, ends trimmed."""

    model_config = ConfigDict(extra="forbid")

    title: str


class SessionSetAreaParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    area: WorkArea | None = Field(
        description="The work area to file this chat under, or null to clear it."
    )


class SessionSetAreaResult(BaseModel):
    """The chat's work area as stored after the user's choice."""

    model_config = ConfigDict(extra="forbid")

    area: WorkArea | None


class SessionSetModelParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    model_override: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        description="Model override for this chat, or null to use the profile default.",
    )
    effort_override: Effort | None = Field(
        default=None,
        description="Reasoning effort override for this chat, or null to use the default.",
    )


class SessionSetModelResult(BaseModel):
    """The chat's model and reasoning effort overrides as stored."""

    model_config = ConfigDict(extra="forbid")

    model_override: str | None
    effort_override: Effort | None


class ReplyRateParams(Keyed):
    """The user's thumbs on the reply to one of their messages; null takes them off.

    `message_id` is the user's message the reply answers: its id in session.history, or from
    prompt.submit.
    """

    model_config = ConfigDict(extra="forbid")

    session_id: str
    message_id: int
    rating: ReplyRating | None


class ReplyRateResult(BaseModel):
    """The reply's rating as stored."""

    model_config = ConfigDict(extra="forbid")

    rating: ReplyRating | None


class SessionTitlePayload(BaseModel):
    """The session's new title: the model's or the user's own."""

    model_config = ConfigDict(extra="forbid")

    title: str


class SessionSearchParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(
        min_length=1,
        max_length=500,
        description="The user's words; nothing in them is read as search syntax.",
    )
    limit: int = Field(default=50, ge=1, le=200)


class SnippetPart(BaseModel):
    """A run of the matching message's text; `match` when it is one of the searched words."""

    model_config = ConfigDict(extra="forbid")

    text: str
    match: bool


class SessionSearchHit(_SessionSummary):
    """A chat session the search found, as the list shows it, with its best match's snippet."""

    snippet: list[SnippetPart]


class SessionSearchResult(BaseModel):
    """The chat sessions holding every word of the query, best match first."""

    model_config = ConfigDict(extra="forbid")

    sessions: list[SessionSearchHit]


class SessionDeleteParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    session_id: str


class SessionDeleteResult(BaseModel):
    """The session and its messages are gone."""

    model_config = ConfigDict(extra="forbid")
