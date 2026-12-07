"""Acting on a meeting's write-up: Tell Atlas to do one of the user's promises, the user's verdict,
and a rewrite with its Undo."""

from typing import Literal

from pydantic import Field

from atlas.api.contracts.meetings import RecordingParams, Wire, WriteUpVerdict
from atlas.api.contracts.request_keys import Keyed


class WriteUpTellParams(Keyed, RecordingParams):
    index: int = Field(
        ge=0,
        le=200,
        description="The promise's place among the write-up's promises (`MeetingPromise.index`).",
    )
    answer: str = Field(
        min_length=1,
        max_length=4000,
        description='The user\'s answer to what Atlas needs ("Go ahead." when it needed nothing).',
    )


type WriteUpTellStatus = Literal["filed", "busy"]


class WriteUpTellResult(Wire):
    """`filed`: Atlas runs it as a task in a chat of its own (the same task when it already was);
    `busy`: Atlas's task queue is full, so nothing was filed."""

    status: WriteUpTellStatus
    session_id: str | None = None
    task_id: str | None = None


class WriteUpRateParams(Keyed, RecordingParams):
    verdict: WriteUpVerdict | None = Field(description="Null takes the verdict back.")
    note: str | None = Field(
        default=None,
        min_length=1,
        max_length=2000,
        description=(
            "What was off, in the user's words; left out, a verdict that stays the same "
            "keeps its note."
        ),
    )


class WriteUpRateResult(Wire):
    verdict: WriteUpVerdict | None


class WriteUpRewriteResult(Wire):
    """The rewrite Atlas is writing: it becomes the meeting's write-up once written (a rewrite
    that fails is set aside, and the meeting keeps the write-up it had)."""

    meeting_id: str
    document_id: str
    task_id: str


class WriteUpUndoResult(Wire):
    write_up_id: str | None = Field(description="The write-up that is the meeting's again.")
