"""Tell us (`feedback.send`): the user's few words kept in the profile, where the builder reads
them for Esoteria."""

from typing import TYPE_CHECKING

from atlas.api.contracts.feedback import FeedbackSendParams, FeedbackSendResult
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.store import guest_feedback

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def send(connection: "RpcConnection", params: FeedbackSendParams) -> FeedbackSendResult:
    if not params.words.strip():
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Write a few words first.")
    now = connection.accounts.clock().timestamp()
    guest_feedback.tell_us(connection.database, params.words, now=now)
    return FeedbackSendResult(kept=True)


FEEDBACK_ANSWERS = (
    rpc(
        "feedback.send",
        send,
        ("Keep a few words the user wrote in Tell us, for Esoteria; refused when only spaces."),
    ),
)
