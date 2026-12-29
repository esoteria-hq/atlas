"""Reconnect counts unique still-held runs, the waiting cards Needs you shows that a lost connection
holds, and undismissed failed cards, by exact connection."""

from contextlib import closing

from atlas.api.connection_holds import holds_by_connection
from atlas.store import connections, custom_mcp, db, failed_cards, sessions, task_states, tasks
from atlas.store.waits import LOST_ACCESS
from tests.api.rpc import Rpc
from tests.api.test_failed_card_words import fail
from tests.api.test_row_titles import draft
from tests.fakes.clock import MovableClock


def test_only_failed_cards_for_the_exact_provider_and_connection_count() -> None:
    with closing(db.connect()) as database:
        slack = connections.save_connection(
            database,
            provider="slack",
            address="user@example.com",
            name="Northwind",
            scopes=(),
            now=1,
        )
        google = connections.save_connection(
            database,
            provider="google",
            address="user@example.com",
            name="User",
            scopes=(),
            now=1,
        )
        pending = draft(database, "Slack to #deals: Acme pilot update")
        failed = draft(database, "Slack to #deals: Globex renewal note")
        dismissed = draft(database, "Slack to #deals: Already dismissed")
        wrong = draft(database, "Slack to #deals: Wrong provider")
        for card in (pending, failed, dismissed):
            database.execute("UPDATE approvals SET connection_id=? WHERE id=?", (slack.id, card.id))
        database.execute("UPDATE approvals SET connection_id=? WHERE id=?", (google.id, wrong.id))
        fail(database, failed)
        fail(database, dismissed)
        fail(database, wrong)
        failed_cards.dismiss(database, dismissed.id, 2)

        held = holds_by_connection(database)

        assert held[slack.id] == ("Post in #deals",)
        assert google.id not in held


def test_held_runs_union_explicit_and_observed_sets_without_duplicates() -> None:
    with closing(db.connect()) as database:
        first = connections.save_connection(
            database,
            provider="slack",
            address="one@example.com",
            name="One",
            scopes=(),
            now=1,
        )
        second = connections.save_connection(
            database,
            provider="slack",
            address="two@example.com",
            name="Two",
            scopes=(),
            now=1,
        )
        sessions.create_session(database, "held", source="job", model="gpt", now=1)
        runs: list[tasks.Task] = []
        for number in range(3):
            run = tasks.begin(
                database,
                session_id="held",
                message_id=0,
                instruction="Read work",
                trigger="event",
                toolset="proactive",
                owner="fixture",
                now=1,
            )
            task_states.wait_on_the_rep(database, run.id, LOST_ACCESS, now=2)
            runs.append(run)
            database.execute(
                "INSERT INTO proactive_observations(id,source,connection_id,resource,version,"
                "occurred_at,context_json,task_id,received_at) "
                "VALUES(?, 'slack.thread', ?, ?, '1', 1, '{}', ?, 1)",
                (f"observed-{number}", first.id, str(number), run.id),
            )
        for run in runs[1:]:
            database.execute(
                "INSERT INTO reconnect_waits(task_id,connection_id) VALUES(?,?)",
                (run.id, second.id),
            )
        task_states.done(database, runs[2].id, now=3)

        held = holds_by_connection(database)

        assert held[first.id] == (None,)
        assert held[second.id] == (None,)


def test_waiting_cards_a_lost_connection_holds_count_off_chats_only() -> None:
    with closing(db.connect()) as database:
        lost = connections.save_connection(
            database,
            provider="slack",
            address="user@example.com",
            name="Northwind",
            scopes=(),
            now=1,
        )
        well = connections.save_connection(
            database,
            provider="slack",
            address="other@example.com",
            name="Globex",
            scopes=(),
            now=1,
        )
        connections.mark_needs_reconnect(database, lost, "Sign in again.")
        held = draft(database, "Slack to #deals: Acme pilot update")
        in_chat = draft(database, "Slack to #deals: From a chat", source="chat")
        fine = draft(database, "Slack to #deals: Globex renewal note")
        for card, account in ((held, lost), (in_chat, lost), (fine, well)):
            database.execute(
                "UPDATE approvals SET connection_id=? WHERE id=?", (account.id, card.id)
            )

        holds = holds_by_connection(database)

        assert holds[lost.id] == ("Post in #deals",)
        assert well.id not in holds


def test_execution_list_counts_the_failed_action_and_the_waiting_draft_it_holds(
    rpc: Rpc, clock: MovableClock
) -> None:
    from atlas.store import watched_stuck_cards

    # The engine ends a stuck card left from an earlier day.
    today = clock().timestamp()

    with closing(db.connect()) as database:
        account = connections.save_connection(
            database,
            provider="slack",
            address="user@example.com",
            name="Northwind",
            scopes=(),
            now=1,
        )
        connections.mark_needs_reconnect(database, account, "Sign in again.")
        pending = draft(database, "Slack to #deals: Acme pilot update")
        failed = draft(database, "Slack to #deals: Globex renewal note")
        for card in (pending, failed):
            database.execute(
                "UPDATE approvals SET connection_id=? WHERE id=?",
                (account.id, card.id),
            )
        fail(database, failed)
        sessions.create_session(database, "connection-card", source="job", model="gpt", now=1)
        task = tasks.begin(
            database,
            session_id="connection-card",
            message_id=0,
            instruction="Reconnect Slack",
            trigger="event",
            toolset="proactive",
            owner="fixture",
            now=today,
        )
        watched_stuck_cards.opened(
            database,
            "connection:" + account.id,
            task.id,
            title="Slack stopped letting Atlas in",
            text="Connect Slack so Atlas can read it.",
            origin_id=account.id,
            fix="connect",
            connector="slack",
            now=today,
        )

    shown = next(card for card in rpc.call("execution.list")["cards"] if card["id"] == task.id)
    assert shown["stuck"]["need"] == "Reconnect Slack so Atlas can carry on with 2 things it holds."


def test_a_waiting_action_through_a_lost_custom_connection_counts_under_it() -> None:
    with closing(db.connect()) as database:
        saved = custom_mcp.save(
            database,
            name="Company CRM",
            url="https://tools.example/mcp",
            auth="oauth",
            tools=[],
            now=1,
        )
        lost = connections.find_connection(database, saved.id)
        assert lost is not None
        connections.mark_needs_reconnect(database, lost, "Sign in again from Connectors.")
        call = {"app": "custom_mcp", "connection": saved.id, "action": "find_contact"}
        card = draft(
            database,
            "Run find contact in Company CRM",
            kind="tool.action",
            payload={"tool": "RunAppAction", "arguments": {**call, "arguments": {}}},
        )
        database.execute("UPDATE approvals SET connection_id=? WHERE id=?", (saved.id, card.id))

        assert len(holds_by_connection(database).get(saved.id, ())) == 1
