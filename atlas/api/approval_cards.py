"""The desk that takes the user's decision on an approval card, publishes each change to the
session and executes an approved card after answering, and at start carries on the cards the last
process left part way. What each place lists is `card_lists`; what a card holds beyond its fields
(a reply's thread, its files) is `card_reads`, the desk's `reads`."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Coroutine, Generator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC
from functools import partial
from typing import Any

from atlas import config
from atlas.api import (
    auto_review_cards,
    card_press_traces,
    draft_mode,
    expired_cards,
    failed_yes_tries,
    held_actions,
    mac_app_cards,
    text_always,
)
from atlas.api.card_publications import CardPublications
from atlas.api.card_reads import CardReads
from atlas.api.card_views import card_viewed, waiting_out
from atlas.api.contracts.approvals import (
    ApprovalCard,
    ApprovalDecideParams,
    CardRateLimited,
)
from atlas.api.group_presses import GroupPresses
from atlas.api.kind_views import view_of
from atlas.api.method_answers import after_the_answer
from atlas.approvals import (
    approvals,
    checked_sends,
    editing_holds,
    revising,
    site_sends,
    spend_approval,
)
from atlas.approvals.spend_approval import PasskeyAssertion
from atlas.authority import AuthorityChanged
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.integrations.cloud_computer import CloudComputerError
from atlas.integrations.errors import ProviderError
from atlas.one_off_tasks import ForgetEverythingRuns, OneOffTasks
from atlas.store import (
    action_reviews,
    approval_attention,
    card_cancellations,
    card_dismissals,
    card_expiries,
    checked_tries,
    draft_rule_choices,
    execution_attention,
    failed_cards,
    screen_hand_overs,
    stuck_cards,
    tasks,
)
from atlas.store.approvals import (
    Card,
    DecidedBy,
    JsonObject,
    cards_of_call,
    find_card,
)
from atlas.store.card_outcomes import Cancelled, Expired
from atlas.store.db import transaction
from atlas.store.lifecycles import APPROVALS

logger = logging.getLogger(__name__)


class CardForgotten(Exception):
    """An approved card Forget everything deleted (with its chat, or a Wake-up's) before its
    action could begin: nothing carries it out."""


class ApprovalDesk:
    """Takes the rep's decisions. Every change reaches every client as approval.update, after
    the decision's answer. Legacy cards execute in the background and notify Rolodex readers;
    dismissed cards release their parked page."""

    def __init__(
        self,
        using: Using,
        publications: CardPublications,
        devices: Devices,
        *,
        rolodex_written: Callable[[], None],
        execute_action: Callable[[Card], Awaitable[Card]] | None = None,
        wake: Callable[[list[Card]], None] = lambda _cards: None,
        one_offs: OneOffTasks,
    ) -> None:
        self._execute_action = execute_action
        # Where each card's action carried out, or page let go, runs (`_in_background`).
        self._one_offs = one_offs
        # Once a card's send has settled, or every card a group's press decided: a chat draft's
        # wakes Atlas in its chat (`chat_wakes`).
        self.presses = GroupPresses(wake)
        self._wake = self.presses.settled
        self._wake_chat = wake
        # Each card whose send waits out its provider's rate limit now (`_waiting_out`).
        self._rate_limited: dict[str, CardRateLimited] = {}
        self._using = using
        # What a card holds beyond its fields: a reply's thread and email, its files.
        self.reads = CardReads(using)
        self._publications = publications
        self._devices = devices
        self._rolodex_written = rolodex_written
        # The cards open in the user's editors now (`approval.editing`), which count as theirs.
        self.editing = editing_holds.EditingHolds(lambda: using.clock().timestamp())

    def hold_while_editing(self, card_id: str, editor: str, *, editing: bool) -> int:
        """`editor` has `card_id` open (`editing`, said again to renew) or closed it: how many
        seconds the card is held as the user's, 0 once let go."""
        if not editing:
            self.editing.release(card_id, editor)
            return 0
        return self.editing.hold(card_id, editor)

    async def rep_sends_it(
        self, approval_id: str, *, expected_revision: int | None = None
    ) -> ApprovalCard:
        """The rep will send a website card's page themselves: its page brought to the front of
        its task's browser first, then the card set aside and the chat's Screen handed to the
        user for it (`screen_hand_overs.send_it_myself`), so the Hand back naming it wakes Atlas to
        check the page. Raises approvals.CardRefused, saying so, when the page is gone (nothing
        was sent, and the card waits as it was)."""
        card = approvals.waiting_card(self._using.database, approval_id)
        if card.kind != "browser.send":
            raise approvals.CardRefused("Only a page on a website can be sent by you yourself.")
        try:
            await site_sends.show_to_rep(card, self._using)
        except CloudComputerError as error:
            logger.warning("couldn't bring a parked page to the front: %s", error)
            raise approvals.CardRefused(
                "The page Atlas filled is gone, so there's nothing to send yourself: ask Atlas to"
                " fill it in again."
            ) from error
        now = self._using.clock().timestamp()
        current = approvals.waiting_card(self._using.database, approval_id)
        approvals.check_revision(current, expected_revision)
        with transaction(self._using.database):
            # Set aside and held by the hand-over together: a card set aside alone would read
            # "Left to you", and its Hand back would check nothing.
            handed = site_sends.set_aside_for_rep(self._using.database, approval_id, now=now)
            screen_hand_overs.send_it_myself(self._using.database, handed.session_id, handed.id)
        self.published(handed)
        return self._viewed(handed)

    async def save_to_drafts(self, params: ApprovalDecideParams) -> ApprovalCard:
        """The user's Save to Drafts on an email card: saved to its mailbox's Drafts, and the card
        closed saying so; nothing is sent. Raises approvals.CardRefused."""
        try:
            saved = await approvals.save_to_drafts(
                params.approval_id,
                self._using,
                now=self._using.clock().timestamp(),
                edits=params.edits.model_dump(exclude_none=True) if params.edits else {},
                expected_revision=params.expected_revision,
            )
        except ProviderError as error:
            raise approvals.CardRefused(f"It couldn't be saved: {error}") from error
        self.published(saved)
        return self._viewed(saved)

    def decide(self, params: ApprovalDecideParams) -> ApprovalCard:
        """Raises approvals.CardRefused (approvals.NeedsAClick for a spoken approve on a
        click-only card, spend_approval.NeedsAPasskey for an approve on a card that spends
        without its passkey's signature)."""
        now = self._using.clock().timestamp()
        loop = asyncio.get_running_loop()
        if params.decision == "dismiss":
            return self._viewed(self.dismiss(params.approval_id, by=params.by))
        if params.decision == "never":
            if params.by != "pressed":
                raise approvals.NeedsAClick()
            held_actions.never_allow(
                self._using.database,
                approvals.waiting_card(self._using.database, params.approval_id),
                now=now,
            )
            return self._viewed(
                self.dismiss(params.approval_id, by=params.by, problem=held_actions.NEVER_ALLOWED)
            )
        if params.decision == "not_now":
            return self.not_now(params.approval_id)
        if params.decision == "back_now":
            return self.back_now(params.approval_id)
        if params.decision == "do_it_myself":
            raise approvals.CardRefused("Send it yourself through rep_sends_it.")
        if params.decision == "try_again":
            return self._try_again(params)
        if params.decision == "always_allow_next_time":
            return self._allow_next_time(params)
        try:
            action_reviews.check(
                self._using.database, params.approval_id, now=self._using.clock().timestamp()
            )
        except AuthorityChanged as error:
            raise approvals.CardRefused(str(error)) from error
        edits = params.edits.model_dump(exclude_none=True) if params.edits else {}
        always = params.decision == "always_allow"
        # Allow these recipients is checked before the yes, for who the send goes to.
        carried = self._rule_to_carry(params, edits) if params.allow_recipients else None
        if always:
            if params.by != "pressed":
                raise approvals.NeedsAClick()
            # Refused before anything changes when the card can't take it (no rule to save, no
            # room for one, or the floor).
            waiting = approvals.waiting_card(self._using.database, params.approval_id)
            approvals.check_revision(waiting, params.expected_revision)
            final = replace(waiting, payload=approvals.edited(waiting, edits))
            held_actions.check_always(self._using.database, final)
        card = approvals.approve(
            self._using.database,
            params.approval_id,
            edits,
            now=now,
            by=params.by,
            expected_revision=params.expected_revision,
            passkey=_assertion(params),
        )
        if always:
            held_actions.always_allow(self._using.database, card, now=now)
        if carried is not None:
            draft_rule_choices.choose(self._using.database, card.id, carried, now=now)
        auto_review_cards.record(
            self._using.database,
            card,
            "always_allowed" if always else "allowed_once",
            now=now,
        )
        loop.call_soon(self.published, card)
        loop.call_soon(self._in_background, self._execute, card)
        for alike in auto_review_cards.allow_alike(
            self._using.database, card, now=now, by=params.by
        ):
            loop.call_soon(self.published, alike)
            loop.call_soon(self._in_background, self._execute, alike)
        return self._viewed(card)

    def _rule_to_carry(self, params: ApprovalDecideParams, edits: JsonObject) -> str:
        """The rule Allow these recipients carries with this Send, for who it goes to (its edits
        applied). Raises approvals.NeedsAClick when it isn't a click, approvals.CardRefused on a
        decision other than approve, a card that offers no rule, or a full Allow automatically."""
        if params.decision != "approve":
            raise approvals.CardRefused("Allow these recipients goes only with Send.")
        if params.by != "pressed":
            raise approvals.NeedsAClick()
        card = approvals.waiting_card(self._using.database, params.approval_id)
        going = replace(card, payload=approvals.edited(card, edits))
        try:
            return draft_mode.send_rule_to_carry(self._using.database, going)
        except ValueError as error:
            raise approvals.CardRefused(str(error)) from error

    def typed_yes(self, card_id: str) -> Card:
        """The user's typed "send it" on a draft card waiting in their chat, which Auto Review
        let go (`tools.typed_yes`): approved as typed and carried out as any yes is. Raises
        approvals.CardRefused (NeedsAClick on a card only a click decides)."""
        database, now = self._using.database, self._using.clock().timestamp()
        try:
            action_reviews.check(database, card_id, now=now)
        except AuthorityChanged as error:
            raise approvals.CardRefused(str(error)) from error
        card = approvals.approve(database, card_id, {}, now=now, by="typed")
        loop = asyncio.get_running_loop()
        loop.call_soon(self.published, card)
        loop.call_soon(self._in_background, self._execute, card)
        return card

    def _allow_next_time(self, params: ApprovalDecideParams) -> ApprovalCard:
        """Always allow next time on an expired chat card: its rule saved to Allow automatically.
        It runs nothing and wakes nobody; only a click takes it. Raises approvals.CardRefused
        (NeedsAClick for a spoken one)."""
        if params.by != "pressed":
            raise approvals.NeedsAClick()
        database = self._using.database
        card = find_card(database, params.approval_id)
        if card is None:
            raise approvals.CardRefused(expired_cards.NOT_OFFERED)
        expired_cards.save_for_next_time(database, card, now=self._using.clock().timestamp())
        asyncio.get_running_loop().call_soon(self.published, card)
        return self._viewed(card)

    def _try_again(self, params: ApprovalDecideParams) -> ApprovalCard:
        """A card whose yes failed with nothing gone runs exactly as approved once more, checked as
        any yes is. Raises approvals.CardRefused when it isn't one."""
        database, now = self._using.database, self._using.clock().timestamp()
        try:
            action_reviews.check(database, params.approval_id, now=now)
        except AuthorityChanged as error:
            raise approvals.CardRefused(str(error)) from error
        failed = find_card(database, params.approval_id)
        if failed is None or not failed_cards.stuck(database, [failed.id]):
            raise approvals.CardRefused("Only a card that didn't go can be tried again.")
        approvals.check_revision(failed, params.expected_revision)
        approvals.check_approval(
            database, failed, failed.payload, now=now, by=params.by, passkey=_assertion(params)
        )
        card = failed_cards.try_again(
            database,
            params.approval_id,
            now=now,
            by=params.by,
            expected_revision=failed.content_revision,
        )
        if card is None:
            raise approvals.CardRefused("Only a card that didn't go can be tried again.")
        self.go_again(card)
        return self._viewed(card)

    def go_again(self, card: Card) -> None:
        """Carry out again a failed card now back at `sending`: the user's Try again, or
        Atlas's own try of a yes that failed (`failed_yes_tries`)."""
        self.presses.going_again(card.id)
        loop = asyncio.get_running_loop()
        loop.call_soon(self.published, card)
        loop.call_soon(self._in_background, self._execute, card)

    def revise(
        self,
        card_id: str,
        edits: dict[str, Any],
        *,
        mailboxes: JsonObject | None = None,
        expected_revision: int | None = None,
        users: dict[str, Any] | None = None,
    ) -> ApprovalCard:
        """Keep the user's change in words on the waiting card (`approvals.revising`), made over
        the user's unsent `users` edits, a Sales quote's Atlas `mailboxes` as
        `mailbox_quotes.for_revision` priced them. Raises approvals.CardRefused."""
        now = self._using.clock().timestamp()
        revised = revising.revise(
            self._using.database,
            card_id,
            edits,
            now=now,
            mailboxes=mailboxes,
            expected_revision=expected_revision,
            users=users,
        )
        return self._changed(revised)

    @property
    def using(self) -> Using:
        """What the desk reaches the rep's connections, and Atlas's own, with."""
        return self._using

    def undo_revise(self, card_id: str, *, expected_revision: int | None = None) -> ApprovalCard:
        """The waiting card as it was before the rep's last change in words. Raises
        approvals.CardRefused."""
        return self._changed(
            revising.undo(self._using.database, card_id, expected_revision=expected_revision)
        )

    def _changed(self, card: Card) -> ApprovalCard:
        after_the_answer(partial(self.published, card))
        return self._viewed(card)

    def _viewed(self, card: Card) -> ApprovalCard:
        viewed = card_viewed(self._using.database, card, now=self._using.clock().timestamp())
        if limited := self._rate_limited.get(card.id):
            return waiting_out(viewed, card, limited)
        return viewed

    @contextmanager
    def _waiting_out(self, card: Card, provider: str, _why: str, seconds: float) -> Generator[None]:
        """While `card`'s send waits for its provider to stop rate limiting, the card says so and
        when Atlas tries again."""
        self._rate_limited[card.id] = CardRateLimited(
            provider=approvals.taking_the_send(card, provider),
            retry_at=self._using.clock().timestamp() + seconds,
        )
        self.published(card)
        try:
            yield
        finally:
            del self._rate_limited[card.id]

    def carry_on(self) -> None:
        """At start, on the app's loop: finish in the background the cards the last process left
        part way (a research whose runs Clay may still be working on)."""
        for card in approvals.carried_on(self._using.database):
            self._in_background(self._carry_on, card)
        for (card_id,) in self._using.database.execute(
            "SELECT a.id FROM approvals a JOIN action_reviews r ON r.card_id=a.id "
            f"JOIN tasks t ON t.id=r.task_id WHERE a.status NOT IN {APPROVALS.sql('in_play')} "
            "AND t.status='waiting' AND t.wait_reason='approval'"
        ).fetchall():
            if card := find_card(self._using.database, card_id):
                self.published(card)
        # A website send a restart left unknown is looked for before the rep is asked.
        for (card_id,) in self._using.database.execute(
            "SELECT a.id FROM approvals a JOIN action_reviews r ON r.card_id=a.id "
            "JOIN tasks t ON t.id=r.task_id WHERE a.kind='browser.send' AND a.status='unknown' "
            "AND t.status='waiting' AND t.wait_reason='reconciliation'"
        ).fetchall():
            if card := find_card(self._using.database, card_id):
                self._in_background(self._look_again, card)
        # So is a checked send: an email, a Slack message or a calendar change.
        checking = checked_tries.unknown(self._using.database)
        for card_id in checking:
            if card := find_card(self._using.database, card_id):
                self._in_background(self._recover_send, card)
        self._recover_send_choices(set(checking))

    def _recover_send_choices(self, checking: set[str]) -> None:
        """Settle choices a stopped process left behind after their send ended."""
        database = self._using.database
        rows = database.execute(
            "SELECT a.id FROM approvals a JOIN ("
            " SELECT card_id FROM draft_rule_choices WHERE outcome='on_send'"
            " UNION SELECT card_id FROM allowed_recipient_choices WHERE outcome='on_send'"
            ") choices ON choices.card_id=a.id"
            f" WHERE a.status NOT IN {APPROVALS.sql('in_play')} ORDER BY a.decided_at, a.id"
        ).fetchall()
        for (card_id,) in rows:
            if card_id not in checking and (card := find_card(database, card_id)):
                self._settle_rule(card)

    async def _recover_send(self, card: Card) -> None:
        looked = await self._look_again(card)
        if self._settle_rule(looked):
            self.published(looked)
        # Settled by this look, it wakes its chat as `_execute`'s own look does.
        self._wake(looked)

    def turn_ended(self, session_id: str) -> None:
        """A run in `session_id` ended (`Agent`'s `turn_ended`, as its task left running): an
        outcome that wakes the chat but settled while that turn went, after its last model call
        read the news, wakes it now, since the turn never heard it. One a group's press still
        holds waits for the press. Never raises: the run has ended either way."""
        try:
            held = self.presses.holding()
            unheard = [
                card
                for card in approvals.cards.unheard(self._using.database, session_id)
                if card.id not in held
            ]
            if unheard:
                self._wake_chat(unheard)
        except Exception:
            logger.exception("waking session %s with what its turn missed failed", session_id)

    def look_for_sent(self, session_id: str, tool_call_id: str) -> None:
        """The checked sends a step carried out at once that Atlas couldn't yet tell went are
        looked for in the background as an approved card's are (`_look_again`): sent once found,
        not sent once they could no longer land, else the user is asked."""
        database = self._using.database
        for card in cards_of_call(database, session_id, tool_call_id):
            if checked_sends.lookable(card, self._using):
                self._in_background(self._look_again, card)

    def recheck_task(self, task_id: str) -> None:
        """The task's waiting cards, heard again as they stand after the user's new direction."""
        database = self._using.database
        for member in tasks.with_subagents(database, task_id):
            rows = database.execute(
                "SELECT a.id FROM approvals a JOIN action_reviews r ON r.card_id=a.id "
                "WHERE r.task_id=? AND a.status='pending'",
                (member.id,),
            ).fetchall()
            self.restate([card_id for (card_id,) in rows])

    def restate(self, card_ids: Sequence[str]) -> None:
        """Cards whose outcome changed though nothing of their own did (the Hand back ending the
        hand-over of cards the user sent themselves): a state revision on, heard again by every
        client. The caller holds the transaction."""
        for card_id in card_ids:
            self._using.database.execute(
                "UPDATE approvals SET state_revision=state_revision+1 WHERE id=?", (card_id,)
            )
            asyncio.get_running_loop().call_soon(self._publish_current, card_id)

    def _publish_current(self, card_id: str) -> None:
        if card := find_card(self._using.database, card_id):
            self.published(card)

    def withdraw_task(self, task_id: str) -> None:
        """Explicit Stop or replacement withdraws uncommitted cards and releases parked pages."""
        rows = self._using.database.execute(
            "SELECT a.id FROM approvals a JOIN action_reviews r ON r.card_id=a.id "
            "WHERE r.task_id=? AND a.status='pending'",
            (task_id,),
        ).fetchall()
        for (card_id,) in rows:
            if (card := find_card(self._using.database, card_id)) and card.status == "pending":
                self.dismiss(card_id, by=None)

    def dismiss(
        self,
        card_id: str,
        *,
        by: DecidedBy | None,
        with_card: str | None = None,
        problem: str | None = None,
        ending: Expired | Cancelled | None = None,
    ) -> Card:
        """The rep's no (`by`), kept for What Atlas did's Bring back, or Atlas withdrawing the card
        (None), saying why in `problem` when there is more to say, and in `ending` when it expired
        or the user's new message cancelled it (`card_outcomes`); `with_card` is the Atlas card
        whose Dismiss took it along. All of it is kept together, or none. Raises
        approvals.CardRefused."""
        database, now = self._using.database, self._using.clock().timestamp()
        if by is not None and (gone := failed_cards.dismiss(database, card_id, now)) is not None:
            # A card that didn't go: the rep is done with it; it stays failed.
            asyncio.get_running_loop().call_soon(self.published, gone)
            return gone
        if by is not None and problem is None:
            problem = mac_app_cards.not_allowed(database, card_id)
        with transaction(database):
            card = approvals.dismiss(database, card_id, now=now, by=by, problem=problem)
            auto_review_cards.let_go(database, card, now=now)
            match ending:
                case Expired(waited=waited):
                    card_expiries.record(database, card_id, now=now, waited=waited)
                case Cancelled():
                    card_cancellations.record(database, card_id, now=now)
                case None:
                    pass
            if by is not None:
                # An Auto Review card's Deny: the action stays refused until the user's next
                # message.
                auto_review_cards.record(database, card, "denied", now=now)
                heading = card_viewed(database, card, now=now).heading
                card_dismissals.record(
                    database, card_id, "approval", heading, now=now, with_card=with_card
                )
        loop = asyncio.get_running_loop()
        if by is not None:
            # A chat approval card's Deny is its action's result: it wakes Atlas (`chat_wakes`),
            # before any client hears it settled.
            loop.call_soon(self._wake, card)
        loop.call_soon(self.published, card)
        loop.call_soon(self._in_background, self._release, card)
        return card

    def not_now(self, card_id: str) -> ApprovalCard:
        """Set the waiting card aside until the rep's next morning (`card_attention`). Raises
        approvals.CardRefused when it no longer waits."""
        database = self._using.database
        until = execution_attention.next_morning(
            self._using.clock().timestamp(), config.rep_timezone() or UTC
        )
        try:
            approval_attention.set_aside(database, card_id, until)
        except ValueError as error:
            raise approvals.CardRefused(str(error)) from error
        card = find_card(database, card_id)
        assert card is not None
        return self._changed(card)

    def back_now(self, card_id: str) -> ApprovalCard:
        """The card set aside with Not now waits for the rep again at once. Raises
        approvals.CardRefused when it no longer waits."""
        try:
            approval_attention.back_now(
                self._using.database, card_id, self._using.clock().timestamp()
            )
        except ValueError as error:
            raise approvals.CardRefused(str(error)) from error
        card = find_card(self._using.database, card_id)
        assert card is not None
        return self._changed(card)

    def bring_back(self, card_id: str) -> ApprovalCard:
        """The rep's dismissed card waits for them again. Raises approvals.CardRefused."""
        with transaction(self._using.database):
            card = approvals.bring_back(self._using.database, card_id)
            card_dismissals.forget(self._using.database, card_id)
        return self._changed(card)

    def _in_background(
        self, work: Callable[[Card], Coroutine[Any, Any, object]], card: Card
    ) -> None:
        # The engine's stop cancels one still going (`OneOffTasks.aclose`); its card is settled as
        # unknown at the next start.
        self._one_offs.spawn("card_action", work(card))

    async def _execute(self, card: Card) -> None:
        try:
            # An Auto Review card holding the card Atlas would have carried out at once.
            inner = auto_review_cards.held(self._using.database, card)
            done = await (self._carry_out_held(card, inner) if inner else self._carry_out(card))
            # A settled chat card wakes Atlas before any client hears it settled, so nothing the
            # user does next lands between the two (`chat_wakes`); one ended unknown wakes once
            # Atlas has looked for it.
            if done.status != "unknown":
                self._settle_rule(done)
                self._wake(done)
            # At once, as it stands: one ended unknown says Atlas is checking whether it went.
            self.published(done)
            looked = await self._look_again(done)
            if done.status == "unknown":
                if self._settle_rule(looked):
                    self.published(looked)
                self._wake(looked)
            # A CRM change has kept its page in step already, from what the CRM read back.
            if "crm.change" in (done.kind, inner.kind if inner else None):
                self._rolodex_written()
        except CardForgotten:
            logger.info(
                "approval card %s went with Forget everything before it was carried out", card.id
            )
            self._ended_quietly(card)
        except AuthorityChanged as error:
            # No more dispatch is allowed. A provider may already have accepted an earlier
            # request in this route, so require reconciliation rather than guessing failure.
            done = approvals.cards.finish(
                self._using.database, card.id, "unknown", problem=str(error)
            )
            if done:
                self.published(done)
            self._ended_quietly(card)
        except Exception:
            logger.exception("executing approval card %s failed", card.id)
            await self._broke(card)
            self._ended_quietly(card)

    def _ended_quietly(self, card: Card) -> None:
        """`card`'s carrying out ended with no wake of its own: a group's press it was in still
        wakes its chat once the rest settle (`group_presses`)."""
        self.presses.settled(find_card(self._using.database, card.id) or card, wakes=False)

    def _settle_rule(self, card: Card) -> bool:
        """Once `card`'s send settled for good, the rule its Send carried is added or dropped
        (`draft_mode.settle_send_rule`), as is the person a text's Always allow carried
        (`text_always.settle`); True when that changed the card."""
        database, now = self._using.database, self._using.clock().timestamp()
        rule = draft_mode.settle_send_rule(database, card, now=now)
        return text_always.settle(database, card, now=now) or rule

    async def _carry_out(self, card: Card) -> Card:
        """Carry out an approved card: a tool's write (or an Auto Review card's action) through
        the run's tools, any other through its integration; an Auto Review card of a call only
        Atlas's run can make carries that run on instead."""
        if auto_review_cards.retried_in_its_run(card):
            database = self._using.database
            said = mac_app_cards.allowed(database, card)
            return await auto_review_cards.carry_run_on(database, card, said)
        if view_of(card.kind).run_by_tools and self._execute_action:
            return await self._written(card, self._execute_action)
        # A CRM change keeps its Rolodex page in step outside `writing`: the page's rewrite
        # refuses a page that is gone, so it never brings back one Forget everything deleted.
        return await approvals.execute(
            card,
            replace(
                self._using,
                before_request=lambda: action_reviews.check(
                    self._using.database, card.id, now=self._using.clock().timestamp()
                ),
                waiting=partial(self._waiting_out, card),
            ),
            self._devices,
        )

    async def _written(self, card: Card, execute_action: Callable[[Card], Awaitable[Card]]) -> Card:
        """A card's action carried out through the tools, which can write the user's data (a held
        Rolodex write): Forget everything waits for it. One that would begin while Forget
        everything runs writes nothing then, and begins once it has finished (or was refused), so
        the user's decision isn't lost; raises CardForgotten when the card went with what Forget
        everything deleted (its chat, a Wake-up's), which nothing then carries out."""
        while True:
            began = False
            try:
                async with self._one_offs.writing():
                    began = True
                    return await execute_action(card)
            except ForgetEverythingRuns:
                if began:
                    raise
            await self._one_offs.forget_finished()
            found = find_card(self._using.database, card.id)
            if found is None:
                raise CardForgotten(card.id)
            card = found

    async def _carry_out_held(self, card: Card, inner: Card) -> Card:
        """An Auto Review card's Allow carries out the card it holds, exactly as Atlas made it and
        decided as the user decided this one, and ends as that one ended; the held card stays an
        internal receipt nobody is shown."""
        now = self._using.clock().timestamp()
        try:
            approved = approvals.approve(
                self._using.database, inner.id, {}, now=now, by=card.decided_by
            )
        except approvals.CardRefused as error:
            done = approvals.cards.finish(
                self._using.database, card.id, "failed", problem=str(error)
            )
            assert done is not None
            return done
        ended = await self._carry_out(approved)
        # The model hears how it went from the Auto Review card alone.
        approvals.cards.heard(self._using.database, inner.id, now=self._using.clock().timestamp())
        done = approvals.cards.finish(
            self._using.database,
            card.id,
            "sent"
            if ended.status == "sent"
            else "unknown"
            if ended.status == "unknown"
            else "failed",
            result_id=ended.result_id,
            result_link=ended.result_link,
            problem=ended.problem,
            outcome=ended.outcome,
        )
        return done or card

    async def _broke(self, card: Card) -> None:
        """An approved card whose carrying out broke ends at once as unknown (it may have gone
        before it broke). Atlas looks for it first, the card saying so while it can; still
        unknown after, the Atlas card whose work prepared it is stuck saying so."""
        done = approvals.interrupted(self._using.database, card.id)
        if done is None:
            return
        self.published(done)
        after = await self._look_again(done)
        if self._settle_rule(after):
            self.published(after)
        if after.status != "unknown":
            return
        if parked_by := action_reviews.task_for(self._using.database, card.id):
            stuck_cards.stuck(
                self._using.database,
                parked_by.id,
                f"Atlas ran into a problem carrying out “{card.summary}”. {after.problem}",
                now=self._using.clock().timestamp(),
            )

    async def _look_for_sent(self, card: Card) -> None:
        """A website send that ended unknown: Atlas looks for it itself before asking the rep
        (`site_sends.look_for_sent`); found, the card shows sent."""
        if await site_sends.look_for_sent(card, self._using) and (
            found := find_card(self._using.database, card.id)
        ):
            self.published(found)

    async def _look_again(self, card: Card) -> Card:
        """A send left unknown is looked for (`checked_sends`, `site_sends`) before the user is
        asked; once Atlas found out, or gave up and asks the user, every client hears the card.
        The card as it stands after."""
        database = self._using.database
        try:
            if checked_sends.lookable(card, self._using):
                checked = card.id in checked_tries.checking(database, [card.id])
                looked = await checked_sends.settle_by_looking(card, self._using)
                if checked or looked.status != "unknown":
                    self.published(looked)
                return looked
            await self._look_for_sent(card)
        except Exception:
            logger.exception("looking for the send of card %s failed", card.id)
            if checked_sends.lookable(card, self._using):
                self.published(checked_sends.give_up(card, self._using))
        return find_card(database, card.id) or card

    async def _carry_on(self, card: Card) -> None:
        try:
            carried = await approvals.carry_on(card, self._using)
            self._settle_rule(carried)
            self.published(carried)
        except Exception:
            logger.exception("carrying on approval card %s failed", card.id)
            await self._broke(card)

    async def _release(self, card: Card) -> None:
        await approvals.release(card, self._using)

    def published(self, card: Card) -> None:
        """Every client hears the card as it stands now (approval.update), its proposing run's
        Trace keeps how its press ended (`card_press_traces`), and a yes that failed on Atlas's
        own work is kept on its Open item (`failed_yeses`)."""
        now = self._using.clock().timestamp()
        action_reviews.settle(self._using.database, card.id, now=now)
        card_press_traces.record(self._using.database, card.id, now=now)
        failed_yes_tries.kept(self._using.database, card.id, now)
        self._publications.update(card.id, retry=self._rate_limited.get(card.id))


def _assertion(params: ApprovalDecideParams) -> PasskeyAssertion | None:
    """The decision's passkey signature as the floor checks it. Raises approvals.CardRefused for
    one that isn't base64."""
    if params.passkey is None:
        return None
    try:
        signature = spend_approval.decoded(params.passkey.signature)
    except ValueError as error:
        raise approvals.CardRefused(spend_approval.NOT_SIGNED) from error
    return PasskeyAssertion(params.passkey.challenge_id, signature)
