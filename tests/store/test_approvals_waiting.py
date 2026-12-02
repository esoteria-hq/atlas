"""The cards of some kinds still waiting for the user, in one session or any: what a chat's next
message cancels and the engine's sweep expires, read by kind and session, never every card."""

from contextlib import closing

from atlas.card_kinds import CardKind
from atlas.store import sessions
from atlas.store.approvals import create_card, dismiss, waiting_in
from atlas.store.db import connect


def test_waiting_in_names_only_the_pending_cards_of_those_kinds_in_that_session() -> None:
    with closing(connect()) as database:
        for session in ("chat", "other"):
            sessions.create_session(database, session, source="chat", model="m", now=1.0)

        def card(session: str, kind: CardKind, call: str) -> str:
            return create_card(
                database,
                session_id=session,
                tool_call_id=call,
                connection_id=None,
                account="Atlas",
                kind=kind,
                payload={},
                summary=call,
                now=1.0,
            ).id

        held = card("chat", "crm.change", "held")
        card("chat", "email.send", "draft")
        elsewhere = card("other", "crm.change", "elsewhere")
        decided = card("chat", "crm.change", "decided")
        dismiss(database, decided, now=2.0, by="pressed")

        in_chat = waiting_in(database, ["crm.change"], session_id="chat")
        anywhere = waiting_in(database, ["crm.change"])

    assert [each.id for each in in_chat] == [held]
    assert {each.id for each in anywhere} == {held, elsewhere}
