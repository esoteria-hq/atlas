"""Pre-turn app and URL connector hints stay lightweight, accurate, and cache-safe."""

from contextlib import closing
from datetime import UTC, datetime

from atlas import paths
from atlas.harness import connector_hints, task_note
from atlas.store import connect_cards, connections, custom_mcp, db, sessions, tasks
from atlas.store.sessions import DisplayMetadata, Message


def test_hints_match_app_urls_and_enabled_hosted_mcp_urls() -> None:
    paths.config_file().write_text("hosted_mcp:\n  enabled: [sentry, vercel, cloudflare]\n")
    with closing(db.connect()) as database:
        sessions.create_session(database, "s1", source="chat", model="gpt", now=1)
        hint = connector_hints.hints(
            database,
            session_id="s1",
            text=(
                "Investigate https://sentry.io/organizations/acme/issues/42/ and "
                "https://app.hubspot.com/contacts/99 and "
                "https://vercel.com/acme/web"
            ),
        )
    lines = hint.splitlines()
    assert len(lines) == 3
    assert "Sentry (`sentry`, hosted MCP)" in lines[0]
    assert "HubSpot (`hubspot`)" in lines[1]
    assert "Vercel (`vercel`, hosted MCP)" in lines[2]


def test_hints_match_aliases_and_whole_words_without_english_false_positives() -> None:
    paths.config_file().write_text(
        "hosted_mcp:\n  enabled: [sentry, supabase, posthog, granola, render, clarify]\n"
    )
    with closing(db.connect()) as database:
        sessions.create_session(database, "s1", source="chat", model="gpt", now=1)
        quiet = connector_hints.hints(
            database,
            session_id="s1",
            text=(
                "Can you clarify how to close the ring buffer, send me a link on Monday, "
                "render the non-linear regression chart, and google the answer?"
            ),
        )
        assert quiet == ""

        matched = connector_hints.hints(
            database,
            session_id="s1",
            text="Check my gmail and jira tickets and posthog events.",
        )
    assert "Google (`google`)" in matched
    assert "Atlassian (`atlassian`)" in matched
    assert "PostHog (`posthog`, hosted MCP)" in matched


def test_hints_skip_healthy_disabled_and_already_waiting_and_mark_reconnect_and_cap_at_3() -> None:
    paths.config_file().write_text(
        "hosted_mcp:\n  enabled: [vercel, supabase, granola, posthog]\n  disabled: [sentry]\n"
    )
    with closing(db.connect()) as database:
        sessions.create_session(database, "s1", source="chat", model="gpt", now=1)
        # Healthy native Slack
        connections.save_connection(
            database, provider="slack", address="maya@acme.com", name="Maya", scopes=(), now=1
        )
        # Lost native Linear
        lost_linear = connections.save_connection(
            database, provider="linear", address="maya@acme.com", name="Maya", scopes=(), now=1
        )
        connections.mark_needs_reconnect(database, lost_linear, "Linear expired", now=2)
        # Healthy Supabase MCP
        custom_mcp.save(
            database,
            name="Supabase",
            url="https://mcp.supabase.com/mcp",
            auth="oauth",
            tools=[],
            now=1,
            preset_id="supabase",
        )
        # Lost Vercel MCP
        lost_vercel = custom_mcp.save(
            database,
            name="Vercel",
            url="https://mcp.vercel.com",
            auth="oauth",
            tools=[],
            now=1,
            preset_id="vercel",
        )
        vercel_conn = connections.find_connection(database, lost_vercel.id)
        assert vercel_conn is not None
        connections.mark_needs_reconnect(database, vercel_conn, "Vercel expired", now=2)
        # Already waiting ConnectCard for Notion
        connect_cards.ask(
            database,
            session_id="s1",
            tool_call_id="c1",
            connector="notion",
            why="to read docs",
            now=3,
        )

        hint = connector_hints.hints(
            database,
            session_id="s1",
            text=(
                "Use slack, fireflies, sentry, supabase, notion, linear, vercel, granola, "
                "posthog, and github."
            ),
        )
    lines = hint.splitlines()
    assert len(lines) == 3
    assert "Slack" not in hint
    assert "Fireflies" not in hint
    assert "Sentry" not in hint
    assert "Supabase" not in hint
    assert "Notion" not in hint
    assert "Linear (`linear`) needs sign-in again" in lines[0]
    assert "Vercel (`vercel`, hosted MCP) needs sign-in again" in lines[1]
    assert "Granola (`granola`, hosted MCP) can be connected" in lines[2]


def test_task_note_injects_connector_hints_only_on_real_chat_user_message() -> None:
    paths.config_file().write_text("hosted_mcp:\n  enabled: [sentry]\n")
    with closing(db.connect()) as database:
        sessions.create_session(database, "s1", source="chat", model="gpt", now=1)
        msg_id = sessions.add_message(
            database, "s1", Message("user", "Investigate sentry issue 123"), now=1
        )
        chat_task = tasks.begin(
            database,
            session_id="s1",
            message_id=msg_id,
            instruction="Check Sentry",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=1,
        )
        user_msg = Message("user", "Investigate sentry issue 123")
        note = task_note.task_note(
            database,
            chat_task,
            frozen_prompt="",
            tools=(),
            history=[user_msg],
            skill_note="",
            closing_request=None,
            reminding=False,
            as_of=datetime(2026, 12, 15, 10, tzinfo=UTC),
        )
        assert "Sentry (`sentry`, hosted MCP)" in note.context

        hidden_note = task_note.task_note(
            database,
            chat_task,
            frozen_prompt="",
            tools=(),
            history=[
                Message("user", "Check sentry", display_metadata=DisplayMetadata(hidden=True))
            ],
            skill_note="",
            closing_request=None,
            reminding=False,
            as_of=datetime(2026, 12, 15, 10, tzinfo=UTC),
        )
        assert "Sentry" not in hidden_note.context

        routine_task = tasks.begin(
            database,
            session_id="s1",
            message_id=msg_id,
            instruction="Check Sentry",
            trigger="routine",
            toolset="routine",
            owner="test",
            now=1,
        )
        routine_note = task_note.task_note(
            database,
            routine_task,
            frozen_prompt="",
            tools=(),
            history=[user_msg],
            skill_note="",
            closing_request=None,
            reminding=False,
            as_of=datetime(2026, 12, 15, 10, tzinfo=UTC),
        )
        assert "Sentry" not in routine_note.context


def test_hints_ignore_malformed_urls_without_raising() -> None:
    paths.config_file().write_text("hosted_mcp:\n  enabled: [sentry, vercel]\n")
    with closing(db.connect()) as database:
        sessions.create_session(database, "s1", source="chat", model="gpt", now=1)
        hint = connector_hints.hints(
            database,
            session_id="s1",
            text=(
                "Ignore malformed URLs like https://[2001:db8::1/odd and "
                "https://example.com:badport/path and http://[::1"
            ),
        )
    assert hint == ""
