"""Unit tests for champion departure detection, Rolodex/open-item linking, and idempotent alerts."""

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from atlas.proactive import champion_departure
from atlas.store import (
    card_urgency,
    db,
    execution_attention,
    execution_cards,
    notifications,
    observations,
    open_items,
    rolodex_pages,
)
from atlas.store.rolodex_pages import Change

NOW = 1_765_000_000.0


def _mail_observation(
    *,
    sender_address: str,
    sender_name: str = "",
    subject: str = "",
    text: str = "",
    to: list[dict[str, str]] | None = None,
    auto_submitted: str = "",
    precedence: str = "",
    from_user: bool = False,
    thread_messages: list[dict[str, object]] | None = None,
    resource: str = "msg-1",
    source: observations.ObservationSource = "mail.changed",
    snippet: str = "",
    headers: str = "",
) -> observations.Observation:
    message: dict[str, object] = {
        "provider_id": resource,
        "message_id": f"<{resource}@mail.test>",
        "thread_id": "thread-1",
        "received": NOW,
        "subject": subject,
        "sender": {"address": sender_address, "name": sender_name},
        "to": to or [{"address": "user@ourcompany.com", "name": "User"}],
        "cc": [],
        "bcc": [],
        "auto_submitted": auto_submitted,
        "precedence": precedence,
    }
    if snippet:
        message["snippet"] = snippet
    if headers:
        message["headers"] = headers
    context: dict[str, object] = {
        "provider": "google" if source == "mail.changed" else "microsoft",
        "from_user": from_user,
        "message": message,
    }
    if thread_messages is not None:
        context["current_thread"] = {
            "thread_id": "thread-1",
            "subject": subject,
            "messages": thread_messages,
        }
    elif text:
        context["current_thread"] = {
            "thread_id": "thread-1",
            "subject": subject,
            "messages": [
                {
                    "message_id": resource,
                    "sender": f"{sender_name} <{sender_address}>"
                    if sender_name
                    else sender_address,
                    "to": "user@ourcompany.com",
                    "cc": "",
                    "date": "Mon, 14 Dec 2026 09:00:00 +0000",
                    "subject": subject,
                    "text": text,
                }
            ],
        }
    return observations.Observation(
        source=source,
        connection_id="conn-mail",
        resource=resource,
        version=resource,
        occurred_at=NOW,
        context=context,
    )


def _write_rolodex_page(path: str, content: str, *, users_word: str | None = None) -> None:
    rolodex_pages.write(
        [Change(path, content)],
        by="user" if users_word else "atlas",
        why="test seed",
        users_word=users_word,
        from_code=True,
    )


def _seed_acme_champion(
    *,
    relationship: str = "prospect",
    deal_stage: str = "negotiating",
    left_out: bool = False,
    labels: list[str] | None = None,
) -> None:
    label_block = f"labels: {labels}\n" if labels else ""
    left_out_block = "left_out:\n  by: user\n  source: chat\n  why: opted out\n" if left_out else ""
    _write_rolodex_page(
        "companies/acme.md",
        "---\n"
        "kind: company\n"
        "name: Acme Corp\n"
        "domains:\n"
        "  - acme.com\n"
        "deals:\n"
        "  - name: Acme Enterprise\n"
        f"    stage: {deal_stage}\n"
        "    amount: 120000\n"
        "    currency: USD\n"
        "    people:\n"
        "      - people/priya-shah\n"
        "updated: 2026-12-01\n"
        "---\n\n# Acme Corp\n",
    )
    _write_rolodex_page(
        "people/priya-shah.md",
        "---\n"
        "kind: person\n"
        "name: Priya Shah\n"
        "handles:\n"
        "  - priya@acme.com\n"
        "company: companies/acme\n"
        "title: VP Engineering\n"
        f"relationship: {relationship}\n"
        f"{label_block}"
        f"{left_out_block}"
        "updated: 2026-12-01\n"
        "---\n\n# Priya Shah\n",
        users_word="user preference" if (labels or left_out) else None,
    )


def _db() -> sqlite3.Connection:
    return db.connect()


class TestDetectSignal:
    def test_gmail_hard_bounce_mailer_daemon(self) -> None:
        obs = _mail_observation(
            sender_address="mailer-daemon@googlemail.com",
            sender_name="Mail Delivery Subsystem",
            subject="Delivery Status Notification (Failure)",
            text=(
                "Address not found\n\n"
                "Your message wasn't delivered to priya@acme.com because the address couldn't "
                "be found, or is unable to receive mail.\n\n"
                "550 5.1.1 The email account that you tried to reach does not exist."
            ),
        )
        signal = champion_departure.detect_signal(
            obs, own_addresses=frozenset({"user@ourcompany.com"})
        )
        assert signal is not None
        assert signal.kind == "hard_bounce"
        assert signal.departed_email == "priya@acme.com"
        assert "550" in signal.evidence or "Address not found" in signal.evidence

    def test_exchange_postmaster_bounce_with_final_recipient(self) -> None:
        obs = _mail_observation(
            sender_address="postmaster@acme.com",
            subject="Undeliverable: Q1 renewal proposal",
            text=(
                "Delivery has failed to these recipients or groups:\n"
                "Final-Recipient: rfc822; alex.rivera@acme.com\n"
                "Action: failed\n"
                "Status: 5.1.10\n"
                "Diagnostic-Code: smtp; 550 5.1.10 RESOLVER.ADR.RecipientNotFound; "
                "Recipient not found by SMTP address lookup"
            ),
            source="graph.mail",
        )
        signal = champion_departure.detect_signal(
            obs, own_addresses=frozenset({"user@ourcompany.com"})
        )
        assert signal is not None
        assert signal.kind == "hard_bounce"
        assert signal.departed_email == "alex.rivera@acme.com"

    def test_hard_bounce_falls_back_to_prior_outbound_thread_recipient(self) -> None:
        obs = _mail_observation(
            sender_address="mailer-daemon@mail.acme.com",
            subject="Mail delivery failed: returning message to sender",
            thread_messages=[
                {
                    "message_id": "msg-out",
                    "sender": "User <user@ourcompany.com>",
                    "to": "Priya Shah <priya@acme.com>",
                    "cc": "",
                    "date": "Mon, 14 Dec 2026 08:55:00 +0000",
                    "subject": "Q1 rollout",
                    "text": "Following up on the signed order form.",
                },
                {
                    "message_id": "msg-1",
                    "sender": "mailer-daemon@mail.acme.com",
                    "to": "user@ourcompany.com",
                    "cc": "",
                    "date": "Mon, 14 Dec 2026 09:00:00 +0000",
                    "subject": "Mail delivery failed: returning message to sender",
                    "text": "550 5.1.1 User unknown. Permanent delivery failure.",
                },
            ],
        )
        signal = champion_departure.detect_signal(
            obs, own_addresses=frozenset({"user@ourcompany.com"})
        )
        assert signal is not None
        assert signal.kind == "hard_bounce"
        assert signal.departed_email == "priya@acme.com"

    @pytest.mark.parametrize(
        ("subject", "text"),
        [
            (
                "Delivery Status Notification (Delay)",
                "450 4.2.2 The recipient's mailbox is full and cannot accept messages right now.",
            ),
            (
                "Undeliverable: Q1 renewal",
                "451 4.4.1 Message temporarily deferred; server will keep trying for 48 hours.",
            ),
            (
                "Returned mail: see transcript for details",
                "452 4.2.2 Mailbox full - over quota, please try again later.",
            ),
        ],
    )
    def test_soft_bounce_is_not_detected(self, subject: str, text: str) -> None:
        obs = _mail_observation(
            sender_address="mailer-daemon@googlemail.com",
            subject=subject,
            text=text,
        )
        assert (
            champion_departure.detect_signal(obs, own_addresses=frozenset({"user@ourcompany.com"}))
            is None
        )

    def test_departure_auto_reply_extracts_replacement_name_and_email(self) -> None:
        obs = _mail_observation(
            sender_address="priya@acme.com",
            sender_name="Priya Shah",
            subject="Automatic reply: Acme Enterprise renewal",
            auto_submitted="auto-replied",
            text=(
                "Thank you for your email. I am no longer with Acme Corp.\n"
                "Please contact Sarah Chen (sarah@acme.com) going forward for any questions."
            ),
        )
        signal = champion_departure.detect_signal(
            obs, own_addresses=frozenset({"user@ourcompany.com"})
        )
        assert signal is not None
        assert signal.kind == "departure_auto_reply"
        assert signal.departed_email == "priya@acme.com"
        assert signal.departed_name == "Priya Shah"
        assert signal.replacement is not None
        assert signal.replacement.name == "Sarah Chen"
        assert signal.replacement.email == "sarah@acme.com"

    @pytest.mark.parametrize(
        ("body", "expected_name", "expected_email"),
        [
            (
                "I have left Acme as of Friday. Please reach out to Alex Rivera at alex@acme.com.",
                "Alex Rivera",
                "alex@acme.com",
            ),
            (
                "My last day at Acme was Dec 10. All accounts have been handed over to "
                "Marcus Vance <marcus@acme.com>.",
                "Marcus Vance",
                "marcus@acme.com",
            ),
            (
                "I have moved on from Acme. For renewals, contact Raj Mehta, raj@acme.com, "
                "who now owns this account.",
                "Raj Mehta",
                "raj@acme.com",
            ),
            (
                "I am no longer employed at Acme. Please email renewals@acme.com.",
                None,
                "renewals@acme.com",
            ),
            (
                "I have transitioned out of Acme. Contact Jordan Blake (jordan@acme.com) for "
                "anything urgent.",
                "Jordan Blake",
                "jordan@acme.com",
            ),
            (
                "My final day at Acme was Friday. Reach out to Taylor Brooks going forward.",
                "Taylor Brooks",
                None,
            ),
        ],
    )
    def test_departure_auto_reply_variants(
        self, body: str, expected_name: str | None, expected_email: str | None
    ) -> None:
        obs = _mail_observation(
            sender_address="priya@acme.com",
            sender_name="Priya Shah",
            subject="Out of Office: Acme",
            auto_submitted="auto-replied",
            text=body,
        )
        signal = champion_departure.detect_signal(
            obs, own_addresses=frozenset({"user@ourcompany.com"})
        )
        assert signal is not None
        assert signal.kind == "departure_auto_reply"
        assert signal.replacement is not None
        assert signal.replacement.email == expected_email
        assert signal.replacement.name == expected_name

    @pytest.mark.parametrize(
        "body",
        [
            "I am out of office until Monday, returning Jan 12 with limited access to email.",
            "Thanks for reaching out! I'm on vacation and back on Monday. For urgent issues "
            "contact Sarah Chen (sarah@acme.com).",
            "I have limited access to email this week while traveling.",
        ],
    )
    def test_ordinary_vacation_ooo_is_not_detected(self, body: str) -> None:
        obs = _mail_observation(
            sender_address="priya@acme.com",
            sender_name="Priya Shah",
            subject="Automatic reply: Q1 plan",
            auto_submitted="auto-replied",
            text=body,
        )
        assert (
            champion_departure.detect_signal(obs, own_addresses=frozenset({"user@ourcompany.com"}))
            is None
        )

    def test_from_user_is_ignored(self) -> None:
        obs = _mail_observation(
            sender_address="user@ourcompany.com",
            subject="Re: Farewell",
            text="I am no longer with Acme. Please contact Sarah Chen (sarah@acme.com).",
            from_user=True,
        )
        assert (
            champion_departure.detect_signal(obs, own_addresses=frozenset({"user@ourcompany.com"}))
            is None
        )


class TestLinkingAndIdempotency:
    def test_open_deal_champion_raises_urgent_execution_card(self, tmp_path: Path) -> None:
        del tmp_path
        _seed_acme_champion()
        obs = _mail_observation(
            sender_address="priya@acme.com",
            sender_name="Priya Shah",
            subject="Automatic reply: Acme Enterprise",
            auto_submitted="auto-replied",
            text=(
                "I am no longer with Acme Corp. Please contact Sarah Chen (sarah@acme.com) "
                "going forward."
            ),
        )
        with closing(_db()) as database:
            alert = champion_departure.raise_alert_if_matched(database, obs, now=NOW)
            assert alert is not None
            assert alert.created is True
            card = execution_cards.find(database, alert.task_id)
            assert card is not None
            assert card.origin_kind == "follow"
            assert card.origin_id.startswith("champion_departure:priya@acme.com:")
            assert card.visible == 1
            assert card.communication is not None
            assert "Priya Shah" in card.communication
            assert "Acme Enterprise" in card.communication
            assert "Sarah Chen" in card.communication
            assert "sarah@acme.com" in card.communication
            assert "Sarah Chen" in card.your_move
            assert notifications.urgent_reason(database, alert.task_id) is not None
            assert card_urgency.of(database, card, now=NOW) == "now"
            attention = execution_attention.find(database, alert.task_id)
            assert not attention.dismissed
            assert attention.evidence_json != "[]"

    def test_company_domain_fallback_matches_open_deal(self) -> None:
        _seed_acme_champion(deal_stage="negotiating")
        obs = _mail_observation(
            sender_address="mailer-daemon@googlemail.com",
            subject="Delivery Status Notification (Failure)",
            text="550 5.1.1 Address not found: jordan@acme.com does not exist.",
        )
        with closing(_db()) as database:
            alert = champion_departure.raise_alert_if_matched(database, obs, now=NOW)
            assert alert is not None
            assert alert.created is True
            assert alert.affected.company_name == "Acme Corp"
            assert alert.affected.deals[0].name == "Acme Enterprise"

    def test_champion_label_without_open_deal_matches_while_closed_vendor_does_not(self) -> None:
        _seed_acme_champion(relationship="vendor", deal_stage="won", labels=["champion"])
        _write_rolodex_page(
            "people/vendor-only.md",
            "---\n"
            "kind: person\n"
            "name: Pat Vendor\n"
            "handles:\n"
            "  - pat@vendor.example\n"
            "relationship: vendor\n"
            "updated: 2026-12-01\n"
            "---\n\n# Pat Vendor\n",
        )
        champion_obs = _mail_observation(
            sender_address="priya@acme.com",
            sender_name="Priya Shah",
            subject="Automatic reply",
            auto_submitted="auto-replied",
            text="I am no longer with Acme Corp.",
        )
        vendor_obs = _mail_observation(
            sender_address="pat@vendor.example",
            sender_name="Pat Vendor",
            subject="Automatic reply",
            auto_submitted="auto-replied",
            text="I am no longer with Vendor Co.",
        )
        with closing(_db()) as database:
            assert (
                champion_departure.raise_alert_if_matched(database, champion_obs, now=NOW)
                is not None
            )
            assert champion_departure.raise_alert_if_matched(database, vendor_obs, now=NOW) is None

    def test_active_open_item_links_open_item_id(self) -> None:
        _write_rolodex_page(
            "people/dana-reyes.md",
            "---\n"
            "kind: person\n"
            "name: Dana Reyes\n"
            "handles:\n"
            "  - dana@northwind.io\n"
            "relationship: client\n"
            "updated: 2026-12-01\n"
            "---\n\n# Dana Reyes\n",
        )
        with closing(_db()) as database:
            item = open_items.add(
                database,
                {
                    "goal_key": "northwind-renewal",
                    "text": "Get signed renewal from Dana Reyes at Northwind.",
                    "done_when": "Signed renewal received.",
                    "next": "Follow up on redlines.",
                    "waiting_on": "them",
                    "people": ["dana@northwind.io"],
                    "check_at": NOW + 86400,
                },
                evidence="Renewal thread active.",
                task_id="",
                now=NOW,
            )
            obs = _mail_observation(
                sender_address="mailer-daemon@googlemail.com",
                subject="Delivery Status Notification (Failure)",
                text="550 5.1.1 Address not found: dana@northwind.io does not exist.",
            )
            alert = champion_departure.raise_alert_if_matched(database, obs, now=NOW)
            assert alert is not None
            card = execution_cards.find(database, alert.task_id)
            assert card is not None
            assert card.open_item_id == item.id

    def test_unknown_stranger_not_needed_and_left_out_raise_no_card(self) -> None:
        _seed_acme_champion(relationship="not_needed")
        _write_rolodex_page(
            "people/sam-leftout.md",
            "---\n"
            "kind: person\n"
            "name: Sam Leftout\n"
            "handles:\n"
            "  - sam@other.io\n"
            "relationship: prospect\n"
            "left_out:\n"
            "  by: them\n"
            "  source: email\n"
            "  why: unsubscribed\n"
            "updated: 2026-12-01\n"
            "---\n\n# Sam Leftout\n",
        )
        _write_rolodex_page(
            "people/pat-personal.md",
            "---\n"
            "kind: person\n"
            "name: Pat Personal\n"
            "handles:\n"
            "  - pat@friends.io\n"
            "relationship: personal\n"
            "updated: 2026-12-01\n"
            "---\n\n# Pat Personal\n",
        )
        cases: list[dict[str, Any]] = [
            {
                "sender_address": "mailer-daemon@googlemail.com",
                "subject": "Delivery Status Notification (Failure)",
                "text": "550 5.1.1 User unknown: stranger@unknown-domain.example does not exist.",
            },
            {
                "sender_address": "priya@acme.com",
                "sender_name": "Priya Shah",
                "subject": "Automatic reply",
                "auto_submitted": "auto-replied",
                "text": "I am no longer with Acme Corp.",
            },
            {
                "sender_address": "sam@other.io",
                "sender_name": "Sam Leftout",
                "subject": "Automatic reply",
                "auto_submitted": "auto-replied",
                "text": "I have left Other Inc.",
            },
            {
                "sender_address": "pat@friends.io",
                "sender_name": "Pat Personal",
                "subject": "Automatic reply",
                "auto_submitted": "auto-replied",
                "text": "I am no longer at Friends Co.",
            },
        ]
        with closing(_db()) as database:
            for case in cases:
                obs = _mail_observation(**case)
                assert champion_departure.raise_alert_if_matched(database, obs, now=NOW) is None
            count = database.execute("SELECT COUNT(*) FROM execution_cards").fetchone()[0]
            assert count == 0

    def test_replaying_or_second_bounce_is_strictly_idempotent(self) -> None:
        _seed_acme_champion()
        first = _mail_observation(
            resource="msg-bounce-1",
            sender_address="mailer-daemon@googlemail.com",
            subject="Delivery Status Notification (Failure)",
            text="550 5.1.1 Address not found: priya@acme.com does not exist.",
        )
        second = _mail_observation(
            resource="msg-bounce-2",
            sender_address="postmaster@acme.com",
            subject="Undeliverable: Follow-up",
            text="Final-Recipient: rfc822; priya@acme.com\n550 5.1.10 Recipient not found.",
        )
        with closing(_db()) as database:
            one = champion_departure.raise_alert_if_matched(database, first, now=NOW)
            assert one is not None and one.created is True

            replay = champion_departure.raise_alert_if_matched(database, first, now=NOW + 10)
            assert replay is not None and replay.created is False
            assert replay.task_id == one.task_id

            another = champion_departure.raise_alert_if_matched(database, second, now=NOW + 20)
            assert another is not None and another.created is False
            assert another.task_id == one.task_id

            execution_attention.dismiss(database, one.task_id, NOW + 30)
            after_dismiss = champion_departure.raise_alert_if_matched(
                database, second, now=NOW + 40
            )
            assert after_dismiss is not None and after_dismiss.created is False
            assert after_dismiss.task_id == one.task_id

            count = database.execute("SELECT COUNT(*) FROM execution_cards").fetchone()[0]
            assert count == 1
