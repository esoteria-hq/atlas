"""Acting on a meeting's write-up: the RPC descriptors for Tell Atlas, the verdict and rewrites."""

from atlas.api.contracts.meetings import RecordingChangeParams
from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.write_ups import (
    WriteUpRateParams,
    WriteUpRateResult,
    WriteUpRewriteResult,
    WriteUpTellParams,
    WriteUpTellResult,
    WriteUpUndoResult,
)

WRITE_UP_TELL = MethodContract(
    "write_up.tell",
    WriteUpTellParams,
    WriteUpTellResult,
    "Ask Atlas to do one of the user's promises from the meeting's write-up, with the user's"
    " answer to what it needs: a task in a chat of its own, or busy when the queue is full.",
)
WRITE_UP_RATE = MethodContract(
    "write_up.rate",
    WriteUpRateParams,
    WriteUpRateResult,
    "The user's thumbs up or down on the meeting's write-up and what was off; the next"
    " write-up Atlas writes reads the newest of them.",
)
WRITE_UP_REWRITE = MethodContract(
    "write_up.rewrite",
    RecordingChangeParams,
    WriteUpRewriteResult,
    "Write the meeting up again from its transcript as it stands, keeping the earlier"
    " write-up for Undo.",
)
WRITE_UP_UNDO_REWRITE = MethodContract(
    "write_up.undo_rewrite",
    RecordingChangeParams,
    WriteUpUndoResult,
    "Set the rewrite aside and put the write-up it replaced back.",
)

WRITE_UP_METHODS = (
    WRITE_UP_TELL,
    WRITE_UP_RATE,
    WRITE_UP_REWRITE,
    WRITE_UP_UNDO_REWRITE,
)
