"""The reply currently being built, including its cards and tool steps."""

from dataclasses import asdict, dataclass, field

from atlas.api import run_payloads
from atlas.api.contracts.approvals import ApprovalCard
from atlas.api.contracts.events import ReasoningThoughtPayload, ToolWaitingPayload
from atlas.api.contracts.stored_sessions import (
    HistoryAiChange,
    HistoryApproval,
    HistoryCorrection,
    HistoryPart,
    HistorySentMessage,
    HistoryText,
    HistoryToolStep,
)
from atlas.api.history import (
    StepOutcome,
    code_detail,
    finish_tool_step,
    message_cards,
    sent_part,
    tool_step,
)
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
from atlas.tools.step_words import thought_line
from atlas.tools.toolsets import SEND_TO_USER

# The most thoughts the reply keeps, latest last, and the most of a step's live output, its end.
THOUGHTS_KEPT = 50
STEP_OUTPUT_CHARS = 16_000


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
    ai_changes: list[HistoryAiChange] = field(default_factory=list[HistoryAiChange])
    # The step waiting on a busy provider now, if one is.
    waiting: ToolWaitingPayload | None = None
    # The steps of a quiet run, by id (session.history's `call_ids`).
    call_ids: list[str] = field(default_factory=list[str])
    # What the model thought about so far, as the wire carries it: the latest THOUGHTS_KEPT.
    thoughts: list[ReasoningThoughtPayload] = field(default_factory=list[ReasoningThoughtPayload])
    thought_seconds: float | None = None
    _thought_accumulated: float = 0.0
    _thought_block_start: float | None = None
    _thought_block_last: float | None = None

    def _close_thought_block(self, at: float | None = None) -> None:
        if self._thought_block_start is None:
            return
        end = at if at is not None else self._thought_block_last
        if end is not None:
            self._thought_accumulated += max(0.0, end - self._thought_block_start)
            self.thought_seconds = round(self._thought_accumulated, 2)
        self._thought_block_start = None
        self._thought_block_last = None

    def add(self, event: RunEvent) -> None:
        match event:
            case MessageDelta() | MessageRetract() if self.quiet and not self.streams_reply:
                pass
            case MessageDelta(text=text):
                self._close_thought_block()
                self.text += text
                last = self.parts[-1] if self.parts else None
                another = bool(self.ai_changes) and self.ai_changes[-1].at == len(self.parts)
                if isinstance(last, HistoryText) and not another:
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
            case ToolStart(call_id=call_id, name=name) if self.quiet:
                if name != SEND_TO_USER:
                    self.call_ids.append(call_id)
            case ToolStart(call_id=call_id, name=name, arguments=arguments, at=at):
                self._close_thought_block(at)
                self.parts.append(tool_step(call_id, name, arguments, at=at))
            case ToolWaiting(wait=wait):
                self.waiting = run_payloads.waiting_payload(event) if wait else None
            case ToolOutputDelta():
                self._printed(event)
            case ToolComplete(call_id=call_id, ok=ok, summary=summary, at=at, cards=cards):
                outcome = StepOutcome(
                    ok, summary, at, code_detail(event.detail), result_cards=cards
                )
                finish_tool_step(self.parts, call_id, outcome)
            case Thinking() if not self.quiet:
                self._thought(event)
            case Thinking():
                pass
            case CorrectionTaken(message_id=message_id, text=text):
                correction = HistoryCorrection(kind="correction", message_id=message_id, text=text)
                self.parts.append(correction)
            case Reacted(message_id=message_id, emoji=emoji):
                for part in self.parts:
                    if isinstance(part, HistoryCorrection) and part.message_id == message_id:
                        part.reaction = emoji
            case AiChanged(change=change):
                here = HistoryAiChange(at=len(self.parts), **asdict(change))
                self.ai_changes.append(here)
            case Compacting() | Compacted() | MessageComplete() | SubscriptionFallback():
                pass

    def _printed(self, event: ToolOutputDelta) -> None:
        for part in self.parts:
            if isinstance(part, HistoryToolStep) and part.tool_call_id == event.call_id:
                part.output = (part.output + event.chunk)[-STEP_OUTPUT_CHARS:]
                return

    def _thought(self, event: Thinking) -> None:
        if thought_line(event.text):
            self.thoughts.append(run_payloads.thought_payload(event))
            del self.thoughts[:-THOUGHTS_KEPT]
            if event.at is not None:
                if self._thought_block_start is None:
                    self._thought_block_start = event.at
                self._thought_block_last = event.at
                self.thought_seconds = round(
                    self._thought_accumulated + max(0.0, event.at - self._thought_block_start), 2
                )

    def add_card(self, card: ApprovalCard) -> None:
        self.parts.append(HistoryApproval(kind="approval", card=card))

    def update_card(self, card: ApprovalCard) -> None:
        for part in self.parts:
            if isinstance(part, HistoryApproval) and part.card.id == card.id:
                part.card = card
