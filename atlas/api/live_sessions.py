"""Live sessions in this process: each one's events, replay buffer, running run, clients and, for
a chat, its turn state (`turn_states`). Replay follows Hermes's `tui_gateway/event_replay.py`."""

import asyncio
import logging
import sqlite3
import time
import uuid
from collections import OrderedDict, deque
from collections.abc import AsyncIterator, Callable

from pydantic import BaseModel

from atlas.api import question_notes, run_payloads
from atlas.api.card_publications import CardPublications
from atlas.api.contracts.approvals import (
    ApprovalCard,
    ApprovalRequestPayload,
    ApprovalUpdatePayload,
)
from atlas.api.contracts.cloud_secrets import SecretRequest, SecretRequestPayload
from atlas.api.contracts.compose import QuestionsAskedPayload
from atlas.api.contracts.computer import ScreenRequestedPayload
from atlas.api.contracts.connect_cards import ConnectCard, ConnectCardPayload
from atlas.api.contracts.events import (
    StatusLineClearedPayload,
    StatusLineSetPayload,
    ToolWaitingPayload,
)
from atlas.api.contracts.info_cards import InfoCardsShownPayload
from atlas.api.contracts.mcp_apps import McpAppCardPayload
from atlas.api.contracts.model_setup_cards import ModelSetupCard, ModelSetupCardPayload
from atlas.api.contracts.page_changes import ChangedPage, PagesChangedPayload
from atlas.api.contracts.registry import event_name
from atlas.api.contracts.rpc import (
    EventFrame,
    EventParams,
    ProfileEventFrame,
    ProfileEventParams,
)
from atlas.api.contracts.secure_forms import SecureForm, SecureFormPayload
from atlas.api.contracts.sessions import InflightRun
from atlas.api.contracts.stored_sessions import (
    HistoryInfoCards,
    HistoryScreenRequest,
    SessionTitlePayload,
)
from atlas.api.contracts.turns import TurnStatePayload
from atlas.api.event_buffers import EventBuffers, Outbox, RecentEvents
from atlas.api.history import info_cards, message_cards
from atlas.api.inflight_reply import InflightReply
from atlas.api.request_keys import RequestsGoing
from atlas.api.sent_once import Landing
from atlas.api.task_views import take_over_words
from atlas.api.turn_states import FactsOf, LiveRun, TurnFacts, TurnTeller
from atlas.harness import run_record
from atlas.harness.agent import Clock, Run, utc_now
from atlas.harness.control import ENDED_FIRST, Correction, CorrectionRefused, RunControl
from atlas.harness.events import (
    MessageComplete,
    MessageDelta,
    MessageRetract,
    MessageSent,
    RunEvent,
    Thinking,
    ToolComplete,
    ToolStart,
    ToolWaiting,
)
from atlas.harness.status_lines import StatusUpdate
from atlas.pictures import Picture
from atlas.store import event_numbers
from atlas.store.event_numbers import Numbering, StoredEventNumbers
from atlas.store.question_steps import questions_asked
from atlas.tools.acts import acts
from atlas.tools.step_words import thought_line
from atlas.tools.toolsets import ASK_USER_QUESTION, BROWSER_ASK_USER, SEND_TO_USER
from atlas.work_areas import WorkArea

logger = logging.getLogger(__name__)

# Seconds a session that couldn't reserve numbers (the profile's database held past its wait by
# another process) waits before trying again; its events meanwhile go out on numbers reserved
# already, or wait in order.
RESERVE_AGAIN_AFTER = 1.0


# The approval cards a tool call proposed, by session and call id.
type Proposed = Callable[[str, str], list[ApprovalCard]]
# The Connect card a tool call asked for, by session and call id (`connect_cards.asked_by`).
type ConnectAsked = Callable[[str, str], ConnectCard | None]
# The Model setup card a tool call asked for, by session and call id (`model_setup_cards.asked_by`).
type ModelSetupAsked = Callable[[str, str], ModelSetupCard | None]
# The Secure Form a tool call asked for, by session and call id (`secure_forms.asked_by`).
type FormAsked = Callable[[str, str], SecureForm | None]
# The MCP App card a step answered with, by session and call id (`mcp_app_cards.asked_by`).
type AppShown = Callable[[str, str], McpAppCardPayload | None]
# The Secret request a tool call made, by session and call id (`secret_requests.asked_by`).
type SecretAsked = Callable[[str, str], SecretRequest | None]
# The approval cards still waiting of the work a session's run feeds, as they read now
# (`card_lists.work_cards_by`).
type WorkCards = Callable[[str], list[ApprovalCard]]

_REWRITES_THE_WORK = "PublishResultCard"


def _no_work_cards(_session_id: str) -> list[ApprovalCard]:
    return []


def _none_for_call(_session_id: str, _call_id: str) -> None:
    return None


def _none_proposed(_session_id: str, _call_id: str) -> list[ApprovalCard]:
    return []


def _nobody() -> set["Outbox"]:
    return set()


def _no_chat(_session_id: str) -> TurnFacts | None:
    return None


def _shown_nowhere(_card: ApprovalCard) -> None:
    return None


_TO_EVERY_CLIENT = (ApprovalRequestPayload, ApprovalUpdatePayload, SessionTitlePayload)
_MAY_MOVE_THE_TURN = (ApprovalRequestPayload, ApprovalUpdatePayload, ToolWaitingPayload)


class LiveSession:
    """A session some client has open. Every attached client receives all of its events.

    Its events are numbered on from `numbering` in its epoch, each number reserved in `numbers`
    before its event goes out; `published` hears of each one.
    """

    def __init__(
        self,
        session_id: str,
        buffers: EventBuffers,
        published: Callable[["LiveSession"], None],
        numbering: Numbering,
        numbers: StoredEventNumbers,
        proposed: Proposed = _none_proposed,
        everyone: Callable[[], set[Outbox]] = _nobody,
        connect_asked: ConnectAsked = _none_for_call,
        model_setup_asked: ModelSetupAsked = _none_for_call,
        work_cards: WorkCards = _no_work_cards,
        form_asked: FormAsked = _none_for_call,
        app_shown: AppShown = _none_for_call,
        secret_asked: SecretAsked = _none_for_call,
        turn_facts: FactsOf = _no_chat,
        clock: Clock = utc_now,
        shown_in_its_session: Callable[[ApprovalCard], None] = _shown_nowhere,
        approval_requested: Callable[[ApprovalCard], None] | None = None,
        approvals_updated: Callable[[list[ApprovalCard]], None] | None = None,
        on_voice_memo: Callable[[], None] | None = None,
    ) -> None:
        self.id = session_id
        self._proposed = proposed
        self._approval_requested = approval_requested
        self._approvals_updated = approvals_updated
        self._on_voice_memo = on_voice_memo
        self._shown_in_its_session = shown_in_its_session
        self._app_shown = app_shown
        self._connect_asked = connect_asked
        self._model_setup_asked = model_setup_asked
        self._form_asked = form_asked
        self._secret_asked = secret_asked
        self._work_cards = work_cards
        self._everyone = everyone
        self._clients: set[Outbox] = set()
        self.epoch = numbering.epoch
        self._numbers = numbers
        self._latest_seq = self._reserved_through = numbering.latest_seq
        self._unnumbered: deque[BaseModel] = deque()
        self._reserve_again_at = 0.0
        self._reserving_again: asyncio.TimerHandle | None = None
        self._recent = RecentEvents(buffers, dropped_through=numbering.latest_seq)
        self._published = published
        self._run: asyncio.Task[None] | None = None
        self._control: RunControl | None = None
        self.arrival_order = asyncio.Lock()
        self._inflight: InflightReply | None = None
        self._status_line: str | None = None
        self._on_cloud_computer = False
        self._quiet = False
        self._streams_reply = False
        self._permission_waits: set[str] = set()
        self._stop_asked = False
        self._ended = False
        # Where `session.create` said the chat was started from, until its first message stores
        # the chat with them (`ws._start_run`): before that the chat is this object alone.
        self.area: WorkArea | None = None
        self.starter: str | None = None
        self._turn = TurnTeller(
            session_id,
            turn_facts,
            live=self._live_run,
            send=self._send_turn,
            followed=lambda: bool(self._clients),
            now=lambda: clock().timestamp(),
        )

    def attach(self, client: Outbox) -> None:
        self._clients.add(client)

    def detach(self, client: Outbox) -> None:
        self._clients.discard(client)

    @property
    def running(self) -> bool:
        return self._run is not None

    @property
    def idle(self) -> bool:
        """No run going and no client attached: dropping it loses nothing anyone is watching."""
        return self._run is None and not self._clients

    @property
    def buffered_bytes(self) -> int:
        return self._recent.bytes

    @property
    def latest_seq(self) -> int:
        """The number of the session's latest event, 0 before its first."""
        return self._latest_seq

    @property
    def inflight(self) -> InflightRun | None:
        """The run going now as of the latest event: the user's message and the reply so far."""
        if self._inflight is None:
            return None
        inflight = self._inflight
        return InflightRun(
            prompt=inflight.prompt,
            text=inflight.text,
            parts=[part.model_copy() for part in inflight.parts],
            waiting=inflight.waiting,
            call_ids=list(inflight.call_ids),
            status_line=self._status_line,
            on_cloud_computer=self._on_cloud_computer,
        )

    def seed_status_line(self, update: StatusUpdate | None) -> None:
        if update is not None and update.text is not None and self._status_line is None:
            self._status_line, self._on_cloud_computer = update.text, update.on_cloud_computer

    def set_status_line(self, update: StatusUpdate) -> None:
        if (update.text, update.on_cloud_computer) == (self._status_line, self._on_cloud_computer):
            return
        self._status_line, self._on_cloud_computer = update.text, update.on_cloud_computer
        payload = (
            StatusLineClearedPayload()
            if update.text is None
            else StatusLineSetPayload(text=update.text, on_cloud_computer=update.on_cloud_computer)
        )
        self.publish(payload)

    def start_run(self, prompt: str, run: Run) -> None:
        """Forward the run the user's `prompt` started to the attached clients. One at a time."""
        assert self._run is None, "a session runs one run at a time"
        self._inflight = InflightReply(prompt, run.quiet, streams_reply=run.streams_reply)
        self._control = run.control
        self._quiet = run.quiet
        self._streams_reply = run.streams_reply
        self._stop_asked = self._ended = False
        self._run = asyncio.create_task(self._forward(run.events))
        self.tell_turn()

    def tell_turn(self, *, fresh: bool = False) -> None:
        """Tell the clients following this chat its turn state if it changed since they were last
        told, or always when `fresh` (a client just attached, or asked to stop it)."""
        self._turn.tell(fresh=fresh)

    def _live_run(self) -> LiveRun:
        return LiveRun(
            running=self._run is not None and not self._ended,
            stop_asked=self._stop_asked,
            permission_waits=bool(self._permission_waits),
        )

    def _send_turn(self, state: TurnStatePayload) -> None:
        params = ProfileEventParams(type=event_name(state), payload=state.model_dump(mode="json"))
        frame = ProfileEventFrame(params=params).model_dump_json()
        for client in list(self._clients):
            client.send_snapshot(f"turn.state:{self.id}", frame)

    async def aclose(self) -> None:
        self._turn.close()
        if self._run is not None:
            self._run.cancel()
            await asyncio.gather(self._run, return_exceptions=True)
        if self._reserving_again is not None:
            self._reserving_again.cancel()
        self.close_numbering()

    def close_numbering(self) -> None:
        """This process gives the session no more numbers: the next to open it numbers on from
        its latest event. Publishing after this reserves numbers again. A database held past its
        wait keeps the reservation instead, which the next engine numbers on past (a client
        holding a number reloads), so this never raises for it."""
        try:
            self._numbers.closed(self.id, self._latest_seq)
        except sqlite3.Error:
            logger.warning("session %s's numbering couldn't be closed; it numbers on past", self.id)
            return
        self._reserved_through = self._latest_seq

    def interrupt(self) -> bool:
        """Stop the run going, if one is; its last event, message.complete with status
        interrupted, follows. False when no run is going."""
        if self._control is None:
            return False
        self._control.stop()
        self._stop_asked = True
        self.tell_turn()
        return True

    def correct(
        self,
        text: str,
        told: str | None = None,
        *,
        prepare: Callable[[], str | None] | None = None,
        pictures: tuple[Picture, ...] = (),
        on_recorded: Callable[[int], None] | None = None,
    ) -> Correction:
        """Hand the run going a message the user sent while it works (`RunControl.correct`), with
        what the model reads of it when that isn't the words alone (`told`).

        Raises CorrectionRefused when no run is going, or it is stopping.
        """
        if self._control is None:
            raise CorrectionRefused(ENDED_FIRST)
        return self._control.correct(
            text,
            told,
            prepare=prepare,
            pictures=pictures,
            on_recorded=on_recorded,
            redirect=True,
        )

    async def wait_run(self) -> None:
        """Wait for the current run; a disconnected waiter does not cancel it."""
        if self._run is not None:
            await asyncio.shield(self._run)

    def publish(self, payload: BaseModel) -> None:
        """Send an event to every attached client and keep it for replay; an approval card's
        events and a title go to every client of the profile.

        It is numbered one past the session's latest event, a number reserved in the profile's
        database first: the next block is reserved once half of one is used, so a database held
        by another process for a while delays nothing. Held past the whole block, the event waits
        with any after it, in order, until a reservation succeeds (`RESERVE_AGAIN_AFTER`): this
        never raises for it, and no number goes out unreserved, so none is given twice.
        """
        self._unnumbered.append(payload)
        self._send_unnumbered()

    def _send_unnumbered(self) -> None:
        self._reserving_again = None
        while self._unnumbered:
            if not self._reserved(self._latest_seq + 1):
                self._reserve_again()
                return
            self._send(self._unnumbered.popleft())

    def _reserved(self, seq: int) -> bool:
        left = self._reserved_through - seq
        # real clock: a retry's backoff while another process holds the database
        if left >= event_numbers.RESERVED_AHEAD // 2 or time.monotonic() < self._reserve_again_at:
            return left >= 0
        try:
            self._reserved_through = self._numbers.reserve(self.id, seq)
        except sqlite3.Error:
            logger.warning("session %s couldn't reserve event numbers; trying again", self.id)
            # real clock: a retry's backoff while another process holds the database
            self._reserve_again_at = time.monotonic() + RESERVE_AGAIN_AFTER
            return left >= 0
        return True

    def _reserve_again(self) -> None:
        if self._reserving_again is not None:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        # real clock: a retry's backoff while another process holds the database
        self._reserving_again = loop.call_later(RESERVE_AGAIN_AFTER, self._send_unnumbered)

    def _send(self, payload: BaseModel) -> None:
        self._latest_seq += 1
        params = EventParams(
            type=event_name(payload),
            session_id=self.id,
            seq=self._latest_seq,
            payload=payload.model_dump(mode="json"),
        )
        frame = EventFrame(params=params).model_dump_json()
        if isinstance(payload, ApprovalUpdatePayload) and self._inflight is not None:
            self._inflight.update_card(payload.card)
        self._recent.add(params, len(frame.encode()))
        to_everyone = isinstance(payload, _TO_EVERY_CLIENT)
        for client in self._clients | self._everyone() if to_everyone else self._clients:
            client.send_event(frame)
        self._published(self)
        if isinstance(payload, _MAY_MOVE_THE_TURN):
            self.tell_turn()

    def _publish_cards(self, call_id: str) -> None:
        for card in self._proposed(self.id, call_id):
            if card.session_id == self.id:
                self.show_card(card)
            else:
                self._shown_in_its_session(card)

    def show_card(self, card: ApprovalCard) -> None:
        """A card proposed for this session: in the reply going, and to every client."""
        if self._approval_requested is not None:
            self._approval_requested(card)
        else:
            self.show_card_raw(card)

    def show_card_raw(self, card: ApprovalCard) -> None:
        """Enqueue an already reconciled request, including its in-flight reply part."""
        if self._inflight is not None:
            self._inflight.add_card(card)
        self.publish(ApprovalRequestPayload(card=card))

    def _publish_work_cards(self, complete: ToolComplete) -> None:
        if complete.name == _REWRITES_THE_WORK and complete.ok:
            cards = self._work_cards(self.id)
            if self._approvals_updated is not None:
                self._approvals_updated(cards)
            else:
                for card in cards:
                    self.publish(ApprovalUpdatePayload(card=card))

    def events_since(self, last_seen: int) -> list[EventParams] | None:
        """Every event after `last_seen`, oldest first.

        None when they can't all be given: the replay buffer no longer reaches back that far, or
        `last_seen` is past the session's latest event.
        """
        return self._recent.since(last_seen, self._latest_seq)

    def _publish_questions(self, start: ToolStart | None, complete: ToolComplete) -> None:
        if start is None or not complete.ok:
            return
        if complete.name not in {ASK_USER_QUESTION, SEND_TO_USER}:
            return
        asked = [question_notes.view(each) for each in questions_asked(start.arguments) or []]
        if not asked:
            return
        if self._inflight is not None and self._quiet and complete.name == SEND_TO_USER:
            self._inflight.call_ids.append(complete.call_id)
        self.publish(
            QuestionsAskedPayload(
                tool_call_id=complete.call_id, questions=asked, blocking=complete.ends_run
            )
        )

    def _publish_connect(self, complete: ToolComplete) -> None:
        if not complete.ok:
            return
        if (card := self._connect_asked(self.id, complete.call_id)) is not None:
            self.publish(ConnectCardPayload(card=card))
        if (model_card := self._model_setup_asked(self.id, complete.call_id)) is not None:
            self.publish(ModelSetupCardPayload(card=model_card))
        if (form := self._form_asked(self.id, complete.call_id)) is not None:
            self.publish(SecureFormPayload(form=form))
        if (app := self._app_shown(self.id, complete.call_id)) is not None:
            self.publish(app)
        if (secret := self._secret_asked(self.id, complete.call_id)) is not None:
            self.publish(SecretRequestPayload(request=secret))

    def _shown(self, event: RunEvent) -> bool:
        """Whether clients receive `event` (ADR 2026-11-02)."""
        if not self._quiet:
            return True
        match event:
            case MessageDelta() | MessageRetract():
                return self._streams_reply
            case ToolWaiting(call_id=call_id, wait=wait) if wait is not None and wait.permission:
                self._permission_waits.add(call_id)
                return True
            case ToolWaiting(call_id=call_id, wait=None) if call_id in self._permission_waits:
                self._permission_waits.discard(call_id)
                return True
            case ToolStart() | ToolComplete() | Thinking() | ToolWaiting():
                return False
            case _:
                return True

    def _publish_quiet_card(self, start: ToolStart, complete: ToolComplete) -> None:
        if start.name == BROWSER_ASK_USER:
            purpose, reason = take_over_words(start.arguments)
            requested = ScreenRequestedPayload(
                tool_call_id=complete.call_id, purpose=purpose, reason=reason, at=complete.at
            )
            if self._inflight is not None:
                self._inflight.parts.append(
                    HistoryScreenRequest(kind="screen_request", **dict(requested))
                )
            self.publish(requested)
            return
        cards = info_cards(start.name, start.arguments)
        if not cards:
            return
        shown = InfoCardsShownPayload(tool_call_id=complete.call_id, cards=cards, at=complete.at)
        if self._inflight is not None:
            self._inflight.parts.append(HistoryInfoCards(kind="info_cards", **dict(shown)))
        self.publish(shown)

    async def _forward(self, events: AsyncIterator[RunEvent]) -> None:
        started: dict[str, ToolStart] = {}
        acted = False
        try:
            async for event in events:
                if self._inflight is not None:
                    self._inflight.add(event)
                if isinstance(event, Thinking) and not thought_line(event.text):
                    continue
                if self._shown(event):
                    payload = run_payloads.payload(event)
                    if isinstance(event, MessageComplete):
                        typed = event.to_type and not acted and not event.checked_in
                        calls = list(self._inflight.call_ids) if self._inflight else []
                        payload = payload.model_copy(
                            update={"acted": acted, "to_type": typed, "call_ids": calls}
                        )
                        self._ended = True
                    if isinstance(event, ToolComplete) and event.ok and event.call_id in started:
                        shown = info_cards(event.name, started[event.call_id].arguments)
                        payload = payload.model_copy(update={"info_cards": shown})
                    self.publish(payload)
                    if self._ended:
                        self.tell_turn()
                if (
                    isinstance(event, MessageSent)
                    and event.message.voice_memo
                    and self._on_voice_memo is not None
                ):
                    self._on_voice_memo()
                if isinstance(event, MessageSent) and (
                    cards := message_cards(event.call_id, event.message)
                ):
                    self.publish(
                        InfoCardsShownPayload(tool_call_id=cards.tool_call_id, cards=cards.cards)
                    )
                if isinstance(event, ToolStart):
                    started[event.call_id] = event
                if isinstance(event, ToolComplete):
                    begun = started.get(event.call_id)
                    acted = acted or (
                        event.ok and acts(event.name, begun.arguments if begun else {})
                    )
                    if self._quiet and begun is not None and event.ok:
                        self._publish_quiet_card(begun, event)
                    self._publish_cards(event.call_id)
                    self._publish_questions(started.get(event.call_id), event)
                    self._publish_connect(event)
                    self._publish_work_cards(event)
        except Exception as error:
            if run_record.logged_with_its_run(error):
                logger.error("run in session %s failed: %r", self.id, error)
            else:
                logger.exception("run in session %s failed", self.id)
            self.publish(
                run_payloads.payload(MessageComplete("error", "", "Atlas hit an internal error."))
            )
        finally:
            if self._control is not None:
                self._control.end()
            self._run = None
            self._control = None
            self._inflight = None
            self._quiet = False
            self._streams_reply = False
            self._permission_waits.clear()
            self._stop_asked = self._ended = False
            self.tell_turn()


class LiveSessions:
    """The registry of live sessions, keyed by the same id the session is stored under.

    Each session's events are numbered in its `epoch`, kept in `numbers` (the profile's database,
    `atlas.store.event_numbers`): a session numbers on across engine restarts, so a client that
    saw every event before a restart replays from its number, and one that may have missed some
    is told to reload. Past the caps in `EventBuffers`, idle sessions are dropped, least
    recently used first, with their events; a dropped session is opened again like a stored one
    and numbers on from where it stopped, so a client's numbers stay valid and a replay from
    before the drop is truncated.
    """

    def __init__(
        self,
        buffers: EventBuffers | None = None,
        *,
        numbers: StoredEventNumbers,
        proposed: Proposed = _none_proposed,
        connect_asked: ConnectAsked = _none_for_call,
        model_setup_asked: ModelSetupAsked = _none_for_call,
        work_cards: WorkCards = _no_work_cards,
        form_asked: FormAsked = _none_for_call,
        app_shown: AppShown = _none_for_call,
        secret_asked: SecretAsked = _none_for_call,
        turn_facts: FactsOf = _no_chat,
        on_voice_memo: Callable[[], None] | None = None,
        clock: Clock = utc_now,
    ) -> None:
        self._approvals: CardPublications | None = None
        self.buffers = buffers or EventBuffers()
        self._turn_facts = turn_facts
        self._on_voice_memo = on_voice_memo
        self._clock = clock
        self._numbers = numbers
        self._proposed = proposed
        self.connect_card = connect_asked
        self._model_setup_asked = model_setup_asked
        self._form_asked = form_asked
        self._app_shown = app_shown
        self._secret_asked = secret_asked
        self._work_cards = work_cards
        self.landing = Landing()
        self.requests_going = RequestsGoing()
        self._connected: set[Outbox] = set()
        self._first: list[Callable[[], BaseModel | None]] = []
        self._sessions: OrderedDict[str, LiveSession] = OrderedDict()

    @property
    def approvals(self) -> CardPublications:
        """The profile's explicitly composed card publication owner."""
        if self._approvals is None:
            raise RuntimeError("Approval publications have not been composed.")
        return self._approvals

    @approvals.setter
    def approvals(self, publications: CardPublications) -> None:
        self._approvals = publications

    def _request_approval(self, card: ApprovalCard) -> None:
        if self._approvals is not None:
            self._approvals.request(card.id)
        else:
            self.open(card.session_id).show_card_raw(card)

    def publish_waiting_connect(self, session_id: str, call_id: str) -> None:
        """The Connect card the call `call_id` put up, while it waits, to its chat: a returned
        card's update brings the one asked for its lost app (`returned_cards`)."""
        card = self.connect_card(session_id, call_id)
        if card is not None and card.state == "waiting":
            self.publish(session_id, ConnectCardPayload(card=card))

    def set_voice_memo_hook(self, hook: Callable[[], None] | None) -> None:
        self._on_voice_memo = hook

    def _notify_voice_memo(self) -> None:
        if self._on_voice_memo is not None:
            self._on_voice_memo()

    def _update_approvals(self, cards: list[ApprovalCard]) -> None:
        if self._approvals is not None:
            self._approvals.updates([card.id for card in cards])
        else:
            for card in cards:
                self.publish(card.session_id, ApprovalUpdatePayload(card=card))

    def create(self) -> LiveSession:
        return self._register(uuid.uuid4().hex)

    def get(self, session_id: str) -> LiveSession | None:
        session = self._sessions.get(session_id)
        if session is not None:
            self._sessions.move_to_end(session_id)
        return session

    def open(self, session_id: str) -> LiveSession:
        """The live session for a stored one, registered under its id on first use."""
        return self.get(session_id) or self._register(session_id)

    def forget(self, session_id: str) -> None:
        """Drop a session that no longer exists, its replay buffer and its numbering with it.

        Submitting to it or catching up on it is then refused as not found.
        """
        self._sessions.pop(session_id, None)
        self._numbers.forget(session_id)

    def connect(self, client: Outbox) -> None:
        """A client connected: it hears the `first_tell` events, then every approval card's
        events from now on."""
        for said in self._first:
            if (payload := said()) is not None:
                client.send_event(_profile_frame(payload))
        self._connected.add(client)

    def first_tell(self, said: Callable[[], BaseModel | None]) -> None:
        """Every client connecting from now on first hears the profile event `said` answers as it
        connects, or nothing for None."""
        self._first.append(said)

    @property
    def has_clients(self) -> bool:
        """Whether any client is connected."""
        return bool(self._connected)

    def disconnect(self, client: Outbox) -> None:
        self._connected.discard(client)

    def tell_every_client(self, payload: BaseModel) -> None:
        """Send a profile event (`PROFILE_EVENTS`: about the profile, not a session) to every
        client connected, at once: never numbered or kept for replay. Call it on the loop."""
        frame = _profile_frame(payload)
        for client in list(self._connected):
            client.send_event(frame)

    def invalidate_approvals(self) -> None:
        """Invalidate approval.list with one fixed-size frame per client; coalesce repeats."""
        self.invalidate_pages("approvals")

    def invalidate_pages(self, *pages: ChangedPage) -> None:
        """Push pages.changed at once so every window refreshes without waiting for a poll."""
        if not pages:
            return
        frame = _profile_frame(PagesChangedPayload(pages=list(pages)))
        key = "pages.changed:" + ",".join(sorted(set(pages)))
        for client in list(self._connected):
            client.send_snapshot(key, frame)

    def publish(self, session_id: str, payload: BaseModel) -> None:
        """Publish an event to a session by id, as `LiveSession.publish` does; nothing when it
        isn't live here, except an approval card's or a title's, which opens it, since every
        client gets those. For work that outlives a request, such as a title call or a card's
        outcome."""
        session = self.get(session_id)
        if session is None and isinstance(payload, _TO_EVERY_CLIENT):
            session = self.open(session_id)
        if session is not None:
            session.publish(payload)

    def tell_turn(self, session_id: str, *, fresh: bool = False) -> None:
        """Tell the clients following the chat `session_id` its turn state, as
        `LiveSession.tell_turn` does; nothing when it isn't live here."""
        if (session := self._sessions.get(session_id)) is not None:
            session.tell_turn(fresh=fresh)

    def set_status_line(self, session_id: str, update: StatusUpdate) -> None:
        """Forward a `StatusUpdate` to `session_id` if currently live in this process."""
        if (session := self.get(session_id)) is not None:
            session.set_status_line(update)

    async def aclose(self) -> None:
        await asyncio.gather(*(session.aclose() for session in self._sessions.values()))

    def _register(self, session_id: str) -> LiveSession:
        session = LiveSession(
            session_id,
            self.buffers,
            self._published,
            self._numbers.opened(session_id),
            self._numbers,
            proposed=self._proposed,
            everyone=lambda: self._connected,
            connect_asked=self.connect_card,
            model_setup_asked=self._model_setup_asked,
            work_cards=self._work_cards,
            form_asked=self._form_asked,
            app_shown=self._app_shown,
            secret_asked=self._secret_asked,
            turn_facts=self._turn_facts,
            clock=self._clock,
            shown_in_its_session=lambda card: self.open(card.session_id).show_card(card),
            approval_requested=self._request_approval,
            approvals_updated=self._update_approvals,
            on_voice_memo=self._notify_voice_memo,
        )
        self._sessions[session_id] = session
        self._drop_idle(keep=session)
        return session

    def _published(self, session: LiveSession) -> None:
        if self._sessions.get(session.id) is session:
            self._sessions.move_to_end(session.id)
            self._drop_idle(keep=session)

    def _drop_idle(self, *, keep: LiveSession) -> None:
        total_bytes = sum(session.buffered_bytes for session in self._sessions.values())
        for session in list(self._sessions.values()):
            over = (
                len(self._sessions) > self.buffers.replay_sessions
                or total_bytes > self.buffers.replay_total_bytes
            )
            if not over:
                return
            if session is not keep and session.idle:
                del self._sessions[session.id]
                session.close_numbering()
                total_bytes -= session.buffered_bytes


def _profile_frame(payload: BaseModel) -> str:
    params = ProfileEventParams(type=event_name(payload), payload=payload.model_dump())
    return ProfileEventFrame(params=params).model_dump_json()
