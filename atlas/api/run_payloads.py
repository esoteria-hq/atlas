"""A run's events as the wire payloads a live session sends its clients (`live_sessions`)."""

from dataclasses import asdict

from pydantic import BaseModel

from atlas.api.contracts.events import (
    AiChangedPayload,
    MacPermissionWait,
    MessageCompletePayload,
    MessageCorrectionPayload,
    MessageDeltaPayload,
    MessageReactionPayload,
    MessageRetractPayload,
    MessageSentDeltaPayload,
    MessageSentPayload,
    MessageSentRetractPayload,
    ProviderWait,
    ReasoningThoughtPayload,
    RunUsage,
    StatusUpdatePayload,
    ToolCompletePayload,
    ToolOutputDeltaPayload,
    ToolStartPayload,
    ToolWaitingPayload,
)
from atlas.api.history import code_detail, file_view
from atlas.harness.events import (
    AiChanged,
    Compacted,
    Compacting,
    CorrectionTaken,
    MessageComplete,
    MessageDelta,
    MessageRetract,
    MessageSent,
    MessageSentDelta,
    MessageSentRetract,
    Reacted,
    RunEvent,
    SubscriptionFallback,
    Thinking,
    ToolComplete,
    ToolOutputDelta,
    ToolStart,
    ToolWaiting,
)
from atlas.tools.step_words import step_words, thought_line

# The user's words for compression, after Hermes's status lines.
COMPACTING = "Compacting earlier conversation…"
COMPACTED = "Earlier conversation compacted."


def payload(event: RunEvent) -> BaseModel:
    """The wire payload that carries `event` to the session's clients."""
    match event:
        case MessageDelta(text=text):
            return MessageDeltaPayload(text=text)
        case MessageRetract(text=text):
            return MessageRetractPayload(text=text)
        case MessageSentDelta(call_id=call_id, text=text):
            return MessageSentDeltaPayload(tool_call_id=call_id, text=text)
        case MessageSentRetract(call_id=call_id):
            return MessageSentRetractPayload(tool_call_id=call_id)
        case MessageSent(call_id=call_id, message=message):
            return MessageSentPayload(
                tool_call_id=call_id,
                type=message.type,
                content=message.content,
                images=[file_view(image) for image in message.images],
                attachment=file_view(message.attachment) if message.attachment else None,
                voice_memo=message.voice_memo,
                cards_at=message.cards_at,
                coding_jobs=list(message.coding_jobs),
            )
        case Reacted(message_id=message_id, emoji=emoji):
            return MessageReactionPayload(message_id=message_id, emoji=emoji)
        case ToolStart(call_id=call_id, name=name, arguments=arguments, at=at):
            words = step_words(name, arguments)
            return ToolStartPayload(
                tool_call_id=call_id,
                name=name,
                arguments=arguments,
                doing=words.doing,
                did=words.did,
                at=at,
            )
        case ToolComplete(call_id=call_id, name=name, ok=ok, summary=summary, at=at):
            return ToolCompletePayload(
                tool_call_id=call_id,
                name=name,
                ok=ok,
                summary=summary,
                at=at,
                detail=code_detail(event.detail),
            )
        case ToolWaiting():
            return waiting_payload(event)
        case ToolOutputDelta(call_id=call_id, chunk=chunk, stream=stream, at=at):
            return ToolOutputDeltaPayload(tool_call_id=call_id, chunk=chunk, stream=stream, at=at)
        case Thinking():
            return thought_payload(event)
        case Compacting():
            return StatusUpdatePayload(kind="compacting", text=COMPACTING, compacted_through=None)
        case Compacted(through=through):
            return StatusUpdatePayload(kind="compacted", text=COMPACTED, compacted_through=through)
        case SubscriptionFallback(primary=primary, active=active):
            first = "Claude" if primary == "claude" else "ChatGPT"
            second = "Claude" if active == "claude" else "ChatGPT"
            return StatusUpdatePayload(
                kind="fallback",
                text=f"{first} hit its usage limit. Continuing on your {second} subscription.",
                compacted_through=None,
            )
        case AiChanged(change=change):
            return AiChangedPayload(**asdict(change))
        case CorrectionTaken(message_id=message_id, text=text):
            return MessageCorrectionPayload(message_id=message_id, text=text)
        case MessageComplete(
            status=status,
            text=text,
            error=error,
            usage=usage,
            checked_in=checked_in,
            before_steps=before_steps,
            reason=reason,
            model_held=model_held,
        ):
            return MessageCompletePayload(
                status=status,
                text=text,
                error=error,
                reason=(reason or "other") if status == "error" else None,
                held=model_held,
                usage=RunUsage.model_validate(usage, from_attributes=True),
                checked_in=checked_in,
                before_steps=before_steps,
            )


def thought_payload(event: Thinking) -> ReasoningThoughtPayload:
    """What the model is thinking about: the step line's heading, and the whole summary for
    Atlas Code's Thinking block."""
    return ReasoningThoughtPayload(
        text=thought_line(event.text), at=event.at, detail=event.text.strip() or None
    )


def waiting_payload(event: ToolWaiting) -> ToolWaitingPayload:
    """A step's wait (on a busy provider or the Mac's permission) as the wire carries it."""
    wait = event.wait
    return ToolWaitingPayload(
        tool_call_id=event.call_id,
        wait=None
        if wait is None
        else ProviderWait(
            provider=wait.provider,
            reason=wait.reason,
            seconds=wait.seconds,
            permission=MacPermissionWait.model_validate(wait.permission)
            if wait.permission
            else None,
        ),
    )
