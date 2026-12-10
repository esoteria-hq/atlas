"""The reply currently being built, including its cards and current Status line."""

from dataclasses import dataclass, field

from atlas.api import run_payloads
from atlas.api.contracts.approvals import ApprovalCard
from atlas.api.contracts.events import ToolWaitingPayload
from atlas.api.contracts.stored_sessions import (
    HistoryApproval,
    HistoryCorrection,
    HistoryPart,
    HistorySentMessage,
    HistoryText,
)
from atlas.api.history import finish_tool_step, message_cards, sent_part, tool_step
from atlas.harness.events import (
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
    StatusLine,
    Thinking,
    ToolComplete,
    ToolStart,
    ToolWaiting,
)
from atlas.tools.toolsets import SEND_TO_USER


@dataclass
class InflightReply:
    prompt: str
    # Its clients never see its steps (`Run.quiet`): its messages are its parts, its steps only
    # their ids.
    quiet: bool = False
    # A quiet Compose run still streams its reply text when no draft filter holds it back.
    streams_reply: bool = False
    text: str = ""
    # The reply so far as its words, tool steps and the user's corrections, in order
    # (session.history's shape).
    parts: list[HistoryPart] = field(default_factory=list[HistoryPart])
    # The step waiting on a busy provider now, if one is.
    waiting: ToolWaitingPayload | None = None
    # The steps of a quiet run, by id (session.history's `call_ids`).
    call_ids: list[str] = field(default_factory=list[str])
    # What its Status line says now, and whether a step on the cloud computer runs now.
    status_line: str | None = None
    on_cloud_computer: bool = False

    def add(self, event: RunEvent) -> None:
        match event:
            case MessageDelta() | MessageRetract() if self.quiet and not self.streams_reply:
                pass
            case MessageDelta(text=text):
                self.text += text
                last = self.parts[-1] if self.parts else None
                if isinstance(last, HistoryText):
                    last.text += text
                else:
                    self.parts.append(HistoryText(kind="text", text=text))
            case MessageRetract(text=text):
                last = self.parts[-1] if self.parts else None
                if isinstance(last, HistoryText) and text and last.text.endswith(text):
                    last.text = last.text.removesuffix(text)
                    self.text = self.text.removesuffix(text)
                    if not last.text:
                        self.parts.pop()
            case MessageSentDelta(call_id=call_id, text=text):
                for part in self.parts:
                    if isinstance(part, HistorySentMessage) and part.tool_call_id == call_id:
                        part.content += text
                        return
                self.parts.append(
                    HistorySentMessage(
                        kind="message",
                        tool_call_id=call_id,
                        type="text",
                        content=text,
                        images=[],
                        attachment=None,
                        voice_memo=False,
                    )
                )
            case MessageSentRetract(call_id=call_id):
                self.parts = [
                    part
                    for part in self.parts
                    if not (isinstance(part, HistorySentMessage) and part.tool_call_id == call_id)
                ]
            case MessageSent(call_id=call_id, message=message):
                final = sent_part(call_id, message)
                replaced = False
                if call_id is not None:
                    for index, part in enumerate(self.parts):
                        if isinstance(part, HistorySentMessage) and part.tool_call_id == call_id:
                            self.parts[index] = final
                            replaced = True
                            break
                if not replaced:
                    self.parts.append(final)
                if shown := message_cards(call_id, message):
                    self.parts.append(shown)
            case StatusLine(text=line, on_cloud_computer=on):
                self.status_line, self.on_cloud_computer = line, on
            case ToolStart(call_id=call_id, name=name) if self.quiet:
                if name != SEND_TO_USER:
                    self.call_ids.append(call_id)
            case ToolStart(call_id=call_id, name=name, arguments=arguments, at=at):
                self.parts.append(tool_step(call_id, name, arguments, at=at))
            case ToolWaiting(wait=wait):
                self.waiting = run_payloads.waiting_payload(event) if wait else None
            case ToolComplete(call_id=call_id, ok=ok, summary=summary, at=at):
                finish_tool_step(self.parts, call_id, ok=ok, summary=summary, at=at)
            case CorrectionTaken(message_id=message_id, text=text):
                correction = HistoryCorrection(kind="correction", message_id=message_id, text=text)
                self.parts.append(correction)
            case Reacted(message_id=message_id, emoji=emoji):
                for part in self.parts:
                    if isinstance(part, HistoryCorrection) and part.message_id == message_id:
                        part.reaction = emoji
            case Compacting() | Compacted() | Thinking() | MessageComplete():
                pass

    def add_card(self, card: ApprovalCard) -> None:
        self.parts.append(HistoryApproval(kind="approval", card=card))

    def update_card(self, card: ApprovalCard) -> None:
        for part in self.parts:
            if isinstance(part, HistoryApproval) and part.card.id == card.id:
                part.card = card
