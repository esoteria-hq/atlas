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
