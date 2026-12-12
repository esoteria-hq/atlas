"""Store tracking for OAuth sign-out reasons, repeat Google revocations, and blocked scopes."""

from contextlib import closing

from atlas.store.connections import (
    find_connection,
    mark_needs_reconnect,
    record_blocked_scopes,
    repeat_google_revocation_mode,
    save_connection,
)
from atlas.store.db import connect

DAY = 86400.0


def test_repeat_google_revocation_explains_once_per_day_and_preserves_history() -> None:
    with closing(connect()) as database:
        first = save_connection(
            database,
            provider="google",
            address="maya@acme.com",
            name="Maya",
            scopes=("openid",),
            now=1000.0,
        )
        assert mark_needs_reconnect(
            database, first, "Google revoked Atlas's sign-in.", reason="revoked", now=1000.0 + DAY
        )
        after_first = find_connection(database, first.id)
        assert after_first is not None
        assert after_first.sign_out_reason == "revoked"
        assert after_first.last_revoked_at == 1000.0 + DAY
        assert repeat_google_revocation_mode(after_first) == "none"

        reconnected = save_connection(
            database,
            provider="google",
            address="maya@acme.com",
            name="Maya",
            scopes=("openid",),
            now=1000.0 + 2 * DAY,
        )
        assert reconnected.sign_out_reason is None
        assert reconnected.signed_out_at is None
        assert reconnected.last_revoked_at == 1000.0 + DAY

        assert mark_needs_reconnect(
            database,
            reconnected,
            "Google revoked Atlas's sign-in.",
            reason="revoked",
            now=1000.0 + 3 * DAY,
        )
        after_second = find_connection(database, first.id)
        assert after_second is not None
        assert repeat_google_revocation_mode(after_second) == "full"

        same_day = save_connection(
            database,
            provider="google",
            address="maya@acme.com",
            name="Maya",
            scopes=("openid",),
            now=1000.0 + 3 * DAY + 600.0,
        )
        assert mark_needs_reconnect(
            database,
            same_day,
            "Google revoked Atlas's sign-in.",
            reason="revoked",
            now=1000.0 + 3 * DAY + 1200.0,
        )
        after_third = find_connection(database, first.id)
        assert after_third is not None
        assert repeat_google_revocation_mode(after_third) == "short"

        next_day = save_connection(
            database,
            provider="google",
            address="maya@acme.com",
            name="Maya",
            scopes=("openid",),
            now=1000.0 + 4 * DAY + 1800.0,
        )
        assert mark_needs_reconnect(
            database,
            next_day,
            "Google revoked Atlas's sign-in.",
            reason="revoked",
            now=1000.0 + 4 * DAY + 3600.0,
        )
        after_fourth = find_connection(database, first.id)
        assert after_fourth is not None
        assert repeat_google_revocation_mode(after_fourth) == "full"


def test_blocked_scopes_are_recorded_and_cleared_on_reconnect() -> None:
    with closing(connect()) as database:
        saved = save_connection(
            database,
            provider="google",
            address="maya@acme.com",
            name="Maya",
            scopes=("openid",),
            now=100.0,
            blocked_scopes=("https://www.googleapis.com/auth/calendar",),
        )
        assert saved.blocked_scopes == ("https://www.googleapis.com/auth/calendar",)

        updated = record_blocked_scopes(
            database,
            saved.id,
            (
                "https://www.googleapis.com/auth/calendar",
                "https://www.googleapis.com/auth/drive.file",
            ),
        )
        assert updated is not None
        assert updated.blocked_scopes == (
            "https://www.googleapis.com/auth/calendar",
            "https://www.googleapis.com/auth/drive.file",
        )

        reconnected = save_connection(
            database,
            provider="google",
            address="maya@acme.com",
            name="Maya",
            scopes=("openid", "https://www.googleapis.com/auth/calendar"),
            now=200.0,
            blocked_scopes=(),
        )
        assert reconnected.blocked_scopes == ()
