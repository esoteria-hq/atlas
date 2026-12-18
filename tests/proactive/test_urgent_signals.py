"""Unit tests for deterministic high-severity security/billing/outage signal tagging."""

from __future__ import annotations

from atlas.proactive import urgent_signals


def test_detects_security_billing_and_infrastructure_urgent_signals() -> None:
    sec = urgent_signals.reason(
        {
            "message": {
                "from": "no-reply@accounts.google.com",
                "subject": "Security alert for vivekvkashyap22@gmail.com",
                "snippet": "New Mac sign-in at 18:01 IST.",
            }
        }
    )
    assert sec is not None and "security" in sec

    billing = urgent_signals.reason(
        {
            "message": {
                "from": "aws-billing@amazon.com",
                "subject": "Second payment attempt declined — account suspension in 48 hours",
                "snippet": "Replacement Visa ending in 4412 was declined.",
            }
        }
    )
    assert billing is not None and "billing" in billing

    infra = urgent_signals.reason(
        {
            "message": {
                "from": "no-reply@sns.amazonaws.com",
                "subject": "ALARM: atlas-server-2-silent in US East (Ohio)",
                "snippet": "Server metrics stopped reporting at 14:12 IST.",
            }
        }
    )
    assert infra is not None and "infrastructure" in infra


def test_ignores_marketing_fake_urgency_otps_and_routine_mail() -> None:
    promo = urgent_signals.reason(
        {
            "message": {
                "from": "deals@saas-promo.com",
                "subject": "URGENT: Your 40% discount expires tonight!",
                "headers": "List-Unsubscribe: <mailto:unsub@saas-promo.com>",
                "snippet": "Upgrade before midnight.",
            }
        }
    )
    assert promo is None

    otp = urgent_signals.reason(
        {
            "message": {
                "from": "noreply@auth.example.com",
                "subject": "Your verification code is 825700",
                "snippet": "Use one-time code 825700 to sign in.",
            }
        }
    )
    assert otp is None

    routine = urgent_signals.reason(
        {
            "message": {
                "from": "alex@company.com",
                "subject": "Notes from Tuesday design review",
                "snippet": "Here is the summary link.",
            }
        }
    )
    assert routine is None


def test_prompt_line_wraps_detected_reason() -> None:
    line = urgent_signals.prompt_line(
        {
            "message": {
                "subject": "Security alert: new passkey added",
                "snippet": "A passkey was added on a new Mac.",
            }
        }
    )
    assert "[URGENT_SIGNAL:" in line
    assert "crowd it out" in line
    assert urgent_signals.prompt_line({"message": {"subject": "Weekly notes"}}) == ""


def test_detects_subscription_cancellation_and_refund_failures() -> None:
    canceled = urgent_signals.reason(
        {
            "message": {
                "from": "no-reply@mail.anthropic.com",
                "subject": "Your Claude Ultra subscription was canceled",
                "snippet": "Paid access ended after a failed renewal.",
            }
        }
    )
    assert canceled is not None and "billing" in canceled

    refund = urgent_signals.reason(
        {
            "message": {
                "from": "payments-noreply@google.com",
                "subject": "Google One refund failed",
                "snippet": "Update payment info to receive your refund.",
            }
        }
    )
    assert refund is not None and "billing" in refund


def test_enqueue_stamps_urgent_reason_for_high_severity_event_observations(
    fake_openai: object,
) -> None:
    from contextlib import closing
    from datetime import UTC, datetime

    from atlas.harness.agent import Agent
    from atlas.model_settings import Efforts, LanguageModelConfig
    from atlas.proactive import events
    from atlas.store import notifications
    from atlas.store.db import connect
    from tests.fakes.fake_openai import FakeOpenAI

    assert isinstance(fake_openai, FakeOpenAI)
    now = 1_790_000_000.0
    with closing(connect()) as database:
        agent = Agent(
            database,
            fake_openai.client(),
            language_model=LanguageModelConfig(
                model="gpt-6-luna",
                effort=Efforts(
                    run="high",
                    compression_summary="high",
                    memory_upkeep="high",
                    title="none",
                    rolodex="low",
                    vision="medium",
                ),
                compress_at_tokens=250_000,
            ),
            profile="test",
            clock=lambda: datetime.fromtimestamp(now, UTC),
        )
        urgent_task = events.enqueue(
            agent,
            database,
            events.Observation(
                source="mail.changed",
                connection_id="conn-google",
                resource="thread-sec",
                version="v1",
                occurred_at=now,
                context={
                    "provider": "google",
                    "message": {
                        "subject": "Security alert",
                        "snippet": "New Mac sign-in on your Google Account.",
                    },
                },
            ),
            now,
        )
        routine_task = events.enqueue(
            agent,
            database,
            events.Observation(
                source="mail.changed",
                connection_id="conn-google",
                resource="thread-news",
                version="v1",
                occurred_at=now,
                context={
                    "provider": "google",
                    "message": {
                        "subject": "Weekly newsletter",
                        "snippet": "Five links for your weekend.",
                    },
                },
            ),
            now,
        )
        assert urgent_task is not None and routine_task is not None
        assert notifications.urgent_reason(database, urgent_task) == "High-severity security alert."
        assert notifications.urgent_reason(database, routine_task) is None
