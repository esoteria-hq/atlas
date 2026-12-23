"""Payloads of the events a session pushes to its clients while a run works."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SerializerFunctionWrapHandler, model_serializer

from atlas.api.contracts.code_tools import CodeDiagnostic
from atlas.api.contracts.info_cards import InfoCard

type RunStatus = Literal["complete", "interrupted", "error", "yielded"]
type RunFailure = Literal[
    "model_off", "allowance_used", "your_key", "model_busy", "too_slow", "other"
]
# What a status line is about: compression starting/done, or automatic subscription failover.
type StatusKind = Literal["compacting", "compacted", "fallback"]
type JsonValue = str | int | float | bool | None | list[JsonValue] | dict[str, JsonValue]
type Effort = Literal["none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"]


class MessageDeltaPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str


# What a message Atlas sent is: words (with any images below them), or one file sent alone.
type SentMessageType = Literal["text", "attachment"]


class SentFileView(BaseModel):
    """A file a message of Atlas's carries: a cloud computer file in the spelling a published file
    records (`~/…`), found among the session's published files by that path, or a file on the
    user's Mac as a Mac tool returned its path. `alt` describes it ("" when Atlas gave none)."""

    model_config = ConfigDict(extra="forbid")

    path: str
    alt: str


class MessageSentDeltaPayload(BaseModel):
    """The next streamed piece of a SendToUser text call while the model is still writing it."""

    model_config = ConfigDict(extra="forbid")

    tool_call_id: str = Field(description="The SendToUser call streaming these words.")
    text: str = Field(description="The next decoded text chunk of its `content`.")


class MessageSentRetractPayload(BaseModel):
    """Drop an in-progress streamed SendToUser bubble (cancelled, failed, or non-text send)."""

    model_config = ConfigDict(extra="forbid")

    tool_call_id: str = Field(description="The SendToUser call whose streamed bubble is dropped.")


class MessageSentPayload(BaseModel):
    """A message Atlas sent the user, whole: in a chat, the only words of Atlas's the user sees
    (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md). `tool_call_id` is the
    SendToUser call that sent it; null for the words a run ended on without sending anything
    since its last step, which the engine sent for it. `content` is Markdown; `images` show
    below it; `attachment` is the file a message of type attachment sends."""

    model_config = ConfigDict(extra="forbid")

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


class MessageReactionPayload(BaseModel):
    """Atlas's reaction on the user's message `message_id` (an id from session.history) is now
    `emoji`, a pill on that message; null: Atlas took it off by reacting with the same emoji
    again. One reaction a message, a tapback."""

    model_config = ConfigDict(extra="forbid")

    message_id: int
    emoji: str | None


class StatusLineSetPayload(BaseModel):
    """The Status line beside the orb now says `text`: what Atlas is doing in a few words, in the
    third person ("is checking your calendar"), written automatically for the user's request and
    current work (including live background helpers) or else a fixed phrase for the kind of step it
    runs ("is digging around"; never a tool's name). It stands until the next one or
    status_line.cleared; a message the user sends into the run keeps it until updated or cleared.
    `on_cloud_computer` says whether a step on the cloud computer runs
    now (Atlas's own screen step, or a hand-off to a helper there), whatever the words; sent again
    with the same words when only it changes. It lights the chat's Cloud computer entry."""

    model_config = ConfigDict(extra="forbid")

    text: str
    on_cloud_computer: bool = False


class StatusLineClearedPayload(BaseModel):
    """The Status line says nothing: the step Atlas runs now is plain work, which the moving orb
    says alone, or the run ended (always sent just before its message.complete when the line said
    something)."""

    model_config = ConfigDict(extra="forbid")


class MessageRetractPayload(BaseModel):
    """The reply's last words, `text`, are taken back: the model call that wrote them was given up,
    so they end the words streamed since the reply's last step and come off the end of them."""

    model_config = ConfigDict(extra="forbid")

    text: str


class ToolStartPayload(BaseModel):
    """A tool call is about to run, or a stop kept it from running and its tool.complete follows
    at once. `arguments` is empty when the model sent no JSON object."""

    model_config = ConfigDict(extra="forbid")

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
    at: float | None = Field(default=None, description="When, in Unix seconds.")


class CodeEditDetail(BaseModel):
    """Structured outcome of a `CodeEdit` step."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["edit"] = "edit"
    path: str
    diff: str = ""
    added: int = 0
    removed: int = 0
    diagnostics: list[CodeDiagnostic] = Field(default_factory=list[CodeDiagnostic])


class CodeWriteDetail(BaseModel):
    """Structured outcome of a `CodeWrite` step."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["write"] = "write"
    path: str
    diff: str = ""
    added: int = 0
    removed: int = 0
    created: bool = False
    diagnostics: list[CodeDiagnostic] = Field(default_factory=list[CodeDiagnostic])


class CodeShellDetail(BaseModel):
    """Structured outcome of a `CodeShell` or `CodeTerminateJob` step."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["shell"] = "shell"
    output: str = ""
    exit_code: int | None = None
    running: bool = False
    job_id: str | None = None
    sandboxed: bool = True
    timed_out: bool = False
    spilled_path: str | None = None


class CodeAdvisorDetail(BaseModel):
    """Structured outcome of a `CodeAdvisor` review step."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["advisor"] = "advisor"
    output: str = ""
    advisor_model: str = ""
    advisor_effort: str = ""
    advisor_phase: str = ""


class CodeReadDetail(BaseModel):
    """Structured outcome of a `CodeRead` step."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["read"] = "read"
    path: str
    spilled_path: str | None = None


class CodeSearchDetail(BaseModel):
    """Structured outcome of a `CodeGrep` or `CodeGlob` step."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["search"] = "search"
    match_count: int = 0
    spilled_path: str | None = None


class CodeScriptDetail(BaseModel):
    """Structured outcome of a `CodeScript` (Code Mode) step."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["script"] = "script"
    output: str = ""
    tool_calls: int = 0
    mutated: bool = False
    timed_out: bool = False
    spilled_path: str | None = None


class CodeTaskDetail(BaseModel):
    """Structured outcome of an isolated-worktree `Task` subagent step."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["task"] = "task"
    description: str = ""
    worktree_path: str
    worktree_branch: str = ""
    worktree_changed: bool | None = None
    worktree_cleaned: bool = False
    worktree_summary: str = ""


type CodeStepDetail = Annotated[
    CodeEditDetail
    | CodeWriteDetail
    | CodeShellDetail
    | CodeAdvisorDetail
    | CodeReadDetail
    | CodeSearchDetail
    | CodeScriptDetail
    | CodeTaskDetail,
    Field(discriminator="kind"),
]


type ToolOutputStream = Literal["stdout", "stderr"]


class ToolOutputDeltaPayload(BaseModel):
    """A live stdout or stderr chunk streamed while a tool call (such as `CodeShell`) runs."""

    model_config = ConfigDict(extra="forbid")

    tool_call_id: str
    chunk: str
    stream: ToolOutputStream = "stdout"
    at: float | None = Field(default=None, description="When, in Unix seconds.")


class ToolCompletePayload(BaseModel):
    """A tool call finished: whether it worked, and one short line saying what happened.
    `info_cards`: what a `ShowInfoCards` step that worked showed under the reply; empty for any
    other step. `detail`: structured Atlas Code metadata (diff, exit code, output, advisor)."""

    model_config = ConfigDict(extra="forbid")

    tool_call_id: str
    name: str
    ok: bool
    summary: str
    at: float | None = Field(default=None, description="When, in Unix seconds.")
    info_cards: list[InfoCard] = Field(default_factory=list[InfoCard])
    detail: CodeStepDetail | None = None

    @model_serializer(mode="wrap")
    def _omit_unset_detail(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data = dict(handler(self))
        if self.detail is None:
            data.pop("detail", None)
        return data


type MacPermissionConnector = Literal[
    "apple_notes", "imessage", "mac_files", "mac_commands", "apple_mail", "mac_contacts"
]


type MacPermission = Literal["full_disk_access", "automation", "files_and_folders", "contacts"]


class MacPermissionWait(BaseModel):
    """A Mac tool waiting for the user to let Atlas in on that Mac."""

    model_config = ConfigDict(extra="forbid")

    device_id: str
    device_name: str = Field(description='The Mac as the user named it: "Work MacBook".')
    connector: MacPermissionConnector
    permission: MacPermission = Field(
        description=(
            "What macOS has to allow: Full Disk Access, Automation (of Notes or Mail), Files and "
            "Folders, or Contacts."
        )
    )


class ProviderWait(BaseModel):
    """Atlas waiting before it tries a busy provider again, as the user is told of it."""

    model_config = ConfigDict(extra="forbid")

    provider: str = Field(
        description='The provider as the user knows it: "Slack", "Google" or "Microsoft".'
    )
    reason: str = Field(
        description=(
            "Why, in the user's words: \"it limits how often Atlas may read\" (Slack's "
            'limit on reading conversations) or "it\'s busy".'
        )
    )
    seconds: float = Field(
        description=(
            "About how long, as the provider asked or Atlas chose; Atlas waits at most 2 minutes."
        )
    )
    permission: MacPermissionWait | None = Field(
        default=None,
        description=(
            'Waiting for macOS to let Atlas in on a Mac (a "Waiting for permission on '
            '<Mac>" card, with Open settings), not on a busy provider; null otherwise.'
        ),
    )


class ToolWaitingPayload(BaseModel):
    """A tool step is waiting on a busy provider before trying it again (`wait`), or no longer is
    (`wait` null: the call goes on). Sent as each wait starts and ends, between the step's
    tool.start and tool.complete; every wait ends (null) before its step's tool.complete, Stop
    included, so a client replaying the session's events never keeps one that is over. Live
    only: session.history keeps no waits, and session.resume's `inflight` has the one going.
    When a step waits on several at once, `wait` is the latest still going."""

    model_config = ConfigDict(extra="forbid")

    tool_call_id: str
    wait: ProviderWait | None


class ReasoningThoughtPayload(BaseModel):
    """What Atlas is thinking about before its next step, in the user's words.

    `text` is a heading of the reasoning summary OpenAI streams ("Checking when Acme renews").
    `detail` carries the full reasoning summary markdown when available (used by Atlas Code's
    expandable Thinking block). Live only, never in session.history; the next tool.start,
    message.delta or message.complete moves past it."""

    model_config = ConfigDict(extra="forbid")

    text: str
    at: float | None = Field(default=None, description="When, in Unix seconds.")
    detail: str | None = None


class AiChangedPayload(BaseModel):
    """Another AI answers from here on than the last to answer in the chat: session.history has it
    in the reply's `ai_changes`."""

    model_config = ConfigDict(extra="forbid")

    ai: str = Field(description='As the user knows it: "ChatGPT", "Codex", "your OpenAI key".')
    before: str
    at_its_limit: bool = Field(description="`before` was used up, which is why.")
    until: float | None = Field(description="When its limit resets, if it said (Unix seconds).")


class MessageCorrectionPayload(BaseModel):
    """The run took in a message the user sent while it worked; the reply goes on with it.

    `message_id` is the message as stored, the id session.history and an edit name it by.
    """

    model_config = ConfigDict(extra="forbid")

    message_id: int
    text: str


class StatusUpdatePayload(BaseModel):
    """A passing line on what the run is doing besides writing, `text` worded for the user.

    `compacting`: the session's earlier conversation is being summarized before the next model
    call. `compacted`: done; every message shown up to `compacted_through` (an id from
    session.history) is now compacted and can no longer be edited. A compression that fails
    before the call sends no `compacted`: the run's next event follows.
    """

    model_config = ConfigDict(extra="forbid")

    kind: StatusKind
    text: str
    compacted_through: int | None = Field(description="Null but on `compacted`.")


class RunUsage(BaseModel):
    """Tokens a run's model calls used and what they cost in USD.

    The input splits three ways that add up to everything sent: `input_tokens` were neither read
    from nor written to the prompt cache, `cached_tokens` were read from it and
    `cache_write_tokens` were written to it. `output_tokens` includes the `reasoning_tokens`.
    """

    model_config = ConfigDict(extra="forbid")

    input_tokens: int
    cached_tokens: int
    cache_write_tokens: int
    output_tokens: int
    reasoning_tokens: int
    cost_usd: float


class MessagePostedPayload(BaseModel):
    """Atlas said something in the session by itself, with no run (what a routine the user asked
    for there found): a client showing the session reads its history again."""

    model_config = ConfigDict(extra="forbid")

    message_id: int = Field(
        description="The stored message it said, as session.history numbers it."
    )


class MessageCompletePayload(BaseModel):
    """The run ended: its answer, how it ended, why when it failed, and the run's usage.

    `text` is what the run's last model call wrote, after any tool steps; for a chat's run, which
    talks only through SendToUser, the content of the last message it sent ("" when none), never
    words it kept private, and its `before_steps` is false. `error` is null
    unless status is error. `usage` totals the run's model calls that finished. `acted`: a step
    of a tool that acts worked (`tools.acts.acts`: one that sends, saves, books, changes,
    makes, publishes or remembers something, never a write to Atlas's own Notepad), so `text`
    says what happened rather than being words to put somewhere. `checked_in`: the run ended in a
    Check-in, Atlas telling the user what it has done and asking whether to keep going, so `text`
    is words to read, never to put somewhere either. `to_type`: on a Compose press, whether
    `text` is words to put somewhere (true) or an answer to read (false), as the answer said on
    its opening line; never true when `acted` or `checked_in` is, and null when the answer said
    neither and on every other run, so the pill keeps its own rule.
    """

    model_config = ConfigDict(extra="forbid")

    status: RunStatus
    text: str
    error: str | None = None
    reason: RunFailure | None = Field(
        default=None,
        description=(
            "Why it failed, set only when status is error, so the Compose pill and a held "
            "chat reply can say so: Atlas's model off (its key missing or refused, out of "
            "credit), a free week's Model allowance used up, the user's own key wanted "
            '(Settings › Language), busy, too slow, or "other".'
        ),
    )
    held: bool = Field(
        default=False,
        description=(
            "With status error: the run's task waits for a model nobody can call "
            "and goes on by itself once it works, so the reply comes later rather than "
            'failing (a chat says "Atlas will answer this once its model is back."). A '
            "Compose press is never held. With status yielded: it waits out a plan's limit "
            "(the task's `plan_limit`), so nothing more of it comes until then."
        ),
    )
    usage: RunUsage
    acted: bool = False
    checked_in: bool = False
    to_type: bool | None = None
    before_steps: bool = Field(
        default=False,
        description=(
            "The run ended on steps its last call made after writing `text` (a question "
            "asked in the same call): the words already stand before those steps in the "
            "reply, so they aren't added again."
        ),
    )
    call_ids: list[str] = Field(
        default_factory=list[str],
        description=(
            "The steps a chat's run made, by id, as the stored reply keeps them "
            "(session.history's `call_ids`): it never sends its steps, so a window that "
            "followed it live learns here which calls sit under its reply, a helper's "
            "Take over card among them."
        ),
    )
