"""Tests for Sales Part 2 backend: `sales.summary`, `sales.campaigns_health`, `sales_snapshots`,
DNS deliverability caching, outbound `signal_context`, and Sales routine suggestions."""

from __future__ import annotations

import datetime
import json
from contextlib import closing
from typing import Any

import pytest

from atlas.api import card_bodies, sales_deliverability, sales_handlers
from atlas.store import connections, db, sales_snapshots
from atlas.store.rolodex_page_index import IndexedPage
from atlas.store.rolodex_people import Deal
from tests.api.rpc import Rpc


def _deal(
    *,
    key: str,
    company: str,
    company_name: str,
    name: str,
    stage: str,
    crm_stage: str | None = None,
    amount: float | None = 50_000.0,
    currency: str | None = "USD",
    close: datetime.date | None = None,
    next_step: str | None = "Send pilot terms",
    people: tuple[str, ...] = (),
) -> Deal:
    return Deal(
        key=key,
        company=company,
        company_name=company_name,
        name=name,
        stage=stage,
        crm_stage=crm_stage,
        amount=amount,
        currency=currency,
        close=close,
        next_step=next_step,
        people=people,
        crm=None,
    )


def _person(path: str, name: str, company: str, last_touch: str | None) -> IndexedPage:
    top: dict[str, Any] = {"name": name, "company": company}
    if last_touch is not None:
        top["last_touch"] = last_touch
    return IndexedPage(
        path=path,
        kind="person",
        name=name,
        top=top,
        updated="",
    )


def test_classify_stage_maps_dynamic_crm_labels() -> None:
    assert sales_handlers.classify_stage("lead", "Inbound MQL") == ("leads", 1)
    assert sales_handlers.classify_stage("active", "Discovery Call") == ("qualified", 2)
    assert sales_handlers.classify_stage("open", "Pilot & Pricing") == ("proposal", 3)
    assert sales_handlers.classify_stage("open", "Legal Redline / Commit") == ("closing", 4)


def test_sales_summary_computes_per_currency_funnel_mix_hygiene_and_velocity() -> None:
    now_dt = datetime.datetime(2026, 12, 15, 14, 0, tzinfo=datetime.UTC)
    today = now_dt.date()

    with closing(db.connect()) as database:
        # Seed an earlier weekly snapshot so real velocity % computes cleanly (>= 2 snapshots)
        prev_week = sales_snapshots.week_key_for(today - datetime.timedelta(days=7))
        sales_snapshots.upsert_week(
            database,
            week_key=prev_week,
            currency="USD",
            total_amount=100_000.0,
            deal_count=2,
            closing_amount=40_000.0,
            closing_count=1,
            now=now_dt.timestamp() - 7 * 86400,
        )

        open_deals = [
            _deal(
                key="companies/acme.md#pilot",
                company="companies/acme.md",
                company_name="Acme Corp",
                name="Acme Pilot",
                stage="proposal",
                crm_stage="Pricing Review",
                amount=80_000.0,
                currency="USD",
                close=today + datetime.timedelta(days=7),
                next_step="CFO call",
                people=("people/priya.md",),
            ),
            _deal(
                key="companies/redwood.md#annual",
                company="companies/redwood.md",
                company_name="Redwood Logistics",
                name="Redwood Annual",
                stage="closing",
                crm_stage="Legal Redline",
                amount=50_000.0,
                currency="USD",
                close=today - datetime.timedelta(days=2),
                next_step="",
                people=("people/claire.md",),
            ),
            _deal(
                key="companies/globex.md#eu",
                company="companies/globex.md",
                company_name="Globex Europe",
                name="Globex EU",
                stage="qualified",
                amount=20_000.0,
                currency="EUR",
                close=today + datetime.timedelta(days=14),
                next_step="Security check",
                people=("people/marcus.md",),
            ),
            _deal(
                key="companies/closed.md#won",
                company="companies/closed.md",
                company_name="Closed Co",
                name="Already Won",
                stage="won",
                amount=999_000.0,
                currency="USD",
            ),
        ]
        people = [
            _person("people/priya.md", "Priya Shah", "companies/acme", "2026-12-14"),
            _person("people/claire.md", "Claire Bennett", "companies/redwood", "2026-11-28"),
            _person("people/marcus.md", "Marcus Lee", "companies/globex", "2026-12-13"),
        ]

        # Seed a prospect list row overlapping Acme Corp to trigger CRM Sequence Guard
        database.execute(
            "INSERT INTO prospect_lists (id, name, ask, source, search, created_at) "
            "VALUES ('pl_1', 'Series B Ops', '', 'apollo', '{}', 100.0)"
        )
        database.execute(
            "INSERT INTO prospect_rows (list_id, row, name, company, email) "
            "VALUES ('pl_1', 1, 'Sam Cole', 'Acme Corp', 'sam@acme.com')"
        )
        database.commit()

        result = sales_handlers.build_sales_summary(
            database,
            now_dt=now_dt,
            open_deals=open_deals,
            people=people,
        )

    # Per-currency rollups never mix USD and EUR, and exclude won deals
    assert result.primary_currency == "USD"
    assert [(c.currency, c.in_play_amount, c.closing_amount) for c in result.currencies] == [
        ("USD", 130_000.0, 50_000.0),
        ("EUR", 20_000.0, 0.0),
    ]

    # 4-stage funnel preserves raw stage labels
    by_bucket = {stage.id: stage for stage in result.funnel}
    assert by_bucket["proposal"].count == 1
    assert by_bucket["proposal"].source_stages == ["Pricing Review"]
    assert by_bucket["closing"].count == 1
    assert by_bucket["closing"].amount == 50_000.0

    # Deal mix ranked by USD value
    assert [(s.label, s.amount) for s in result.deal_mix] == [
        ("Acme Corp", 80_000.0),
        ("Redwood Logistics", 50_000.0),
    ]

    # Velocity computed from real previous + current snapshots (+30.0%)
    assert len(result.velocity) == 2
    assert result.velocity_pct == 30.0

    # Deterministic hygiene flags on Redwood (past_due, gone_quiet, no_next_step)
    hygiene = {h.deal_key: h for h in result.deal_hygiene}
    assert "past_due" in hygiene["companies/redwood.md#annual"].flags
    assert "gone_quiet" in hygiene["companies/redwood.md#annual"].flags
    assert "no_next_step" in hygiene["companies/redwood.md#annual"].flags
    assert hygiene["companies/redwood.md#annual"].stage_tier == 4
    assert hygiene["companies/acme.md#pilot"].flags == []

    # Enrichment funnel reflects seeded prospect row
    assert result.enrichment is not None
    assert result.enrichment.enriched == 1

    # CRM Sequence Guard catches Acme Corp overlap
    assert len(result.sequence_guard) == 1
    assert result.sequence_guard[0].company == "Acme Corp"
    assert result.sequence_guard[0].sample_names == ["Sam Cole"]


@pytest.mark.anyio
async def test_campaigns_health_computes_reply_rates_trajectory_and_bounces() -> None:
    now_dt = datetime.datetime(2026, 12, 15, 14, 0, tzinfo=datetime.UTC)
    now_ts = now_dt.timestamp()
    sales_deliverability.clear_cache()

    with closing(db.connect()) as database:
        connections.save_connection(
            database,
            provider="google",
            address="rep@northwind.io",
            name="Rep",
            scopes=("mail.send",),
            now=now_ts,
        )

        plan_json = json.dumps(
            {
                "name": "Series B Ops",
                "mode": "send",
                "audience": "VP Ops",
                "desired_count": 4,
                "sender_connection_id": "conn_1",
                "prospect_list_id": None,
            }
        )
        database.execute(
            "INSERT INTO campaigns "
            "(id, revision, status, origin_task_id, session_id, created_at, updated_at) "
            "VALUES ('cmp_1', 1, 'running', 't1', 's1', ?, ?)",
            (now_ts - 86400 * 3, now_ts),
        )
        database.execute(
            "INSERT INTO campaign_revisions "
            "(campaign_id, revision, plan_json, skills_json, direction_json, task_id, created_at) "
            "VALUES ('cmp_1', 1, ?, '[]', '{}', 't1', ?)",
            (plan_json, now_ts - 86400 * 3),
        )
        database.execute(
            "INSERT INTO campaign_operations "
            "(id, campaign_id, input_key, revision, task_id, call_id, tool, arguments_json, "
            "requirements_json, status, result_json, created_at, updated_at) "
            "VALUES ('op_1', 'cmp_1', 'k1', 1, 't1', 'c1', 'email.send', '{}', '[]', "
            "'completed', NULL, ?, ?)",
            (now_ts - 86400, now_ts - 86400),
        )
        for idx in range(4):
            database.execute(
                "INSERT INTO campaign_messages "
                "(campaign_id, email, sequence_step_id, person_id, operation_id, "
                "connection_id, created_at) "
                "VALUES ('cmp_1', ?, 'step_1', ?, 'op_1', 'conn_1', ?)",
                (f"buyer{idx}@acme.com", f"p_{idx}", now_ts - 86400),
            )
        database.execute(
            "INSERT INTO campaign_events "
            "(id, campaign_id, operation_id, connection_id, external_id, kind, email, "
            "sequence_step_id, thread_id, occurred_at, observed_at, evidence_json) "
            "VALUES ('ev_r1', 'cmp_1', 'op_1', 'conn_1', 'ext_1', 'reply', 'buyer0@acme.com', "
            "'step_1', 'th_1', '2026-12-15T10:00:00Z', ?, '{}')",
            (now_ts - 3600,),
        )
        database.execute(
            "INSERT INTO campaign_events "
            "(id, campaign_id, operation_id, connection_id, external_id, kind, email, "
            "sequence_step_id, thread_id, occurred_at, observed_at, evidence_json) "
            "VALUES ('ev_b1', 'cmp_1', 'op_1', 'conn_1', 'ext_2', 'bounce', 'buyer3@acme.com', "
            "'step_1', 'th_2', '2026-12-15T11:00:00Z', ?, '{}')",
            (now_ts - 1800,),
        )
        database.execute(
            "INSERT INTO campaign_bounced_addresses (email, event_id, observed_at) "
            "VALUES ('buyer3@acme.com', 'ev_b1', ?)",
            (now_ts - 1800,),
        )
        database.commit()

        health = await sales_handlers.build_campaigns_health(
            database,
            now_dt=now_dt,
            check_dns=False,
        )

    assert len(health.campaigns) == 1
    assert health.campaigns[0].name == "Series B Ops"
    assert health.campaigns[0].bounced == 1
    assert len(health.trajectory) == 1
    assert len(health.trajectory[0].days) == 7
    assert health.trajectory[0].days[-1].reply_rate_pct == 25.0

    deliv = health.deliverability
    assert deliv.domain == "northwind.io"
    assert deliv.total_sent == 4
    assert deliv.total_bounced == 1
    assert deliv.bounce_rate_pct == 25.0
    assert deliv.health_score_pct == 75.0
    assert deliv.blocked_bounces == 1
    assert deliv.spf == "not_checked"
    assert len(deliv.inboxes) == 1
    assert deliv.inboxes[0].provider == "google"


def test_sales_rpcs_answer_over_websocket(rpc: Rpc) -> None:
    summary_res = rpc.call("sales.summary", {})
    assert summary_res["currencies"] == []
    assert summary_res["funnel"] == []
    assert summary_res["velocity"] == []

    health_res = rpc.call("sales.campaigns_health", {"check_dns": False})
    assert health_res["campaigns"] == []
    assert health_res["deliverability"]["spf"] == "not_checked"


def test_email_of_parses_optional_signal_context() -> None:
    draft = card_bodies.email_of(
        {
            "to": ["priya@acme.com"],
            "subject": "Columbus DC pilot scope",
            "body": "Saw the new Columbus DC lease go live ahead of your Tuesday CFO call.",
            "signal_context": {
                "provenance_chain": ["Signal: Clay + Call", "Drafted email", "Needs your yes"],
                "generic_template": "Hope you are having a great week! Want to see a demo?",
                "injected_signals": [
                    {
                        "chip_label": "Columbus DC lease",
                        "span_text": "new Columbus DC lease",
                        "source_connector": "Clay",
                    },
                    {
                        "chip_label": "Tuesday CFO call",
                        "span_text": "Tuesday CFO call",
                        "source_connector": "Calendar",
                    },
                ],
            },
        },
        account="rep@northwind.io",
    )
    assert draft.signal_context is not None
    assert draft.signal_context.provenance_chain == [
        "Signal: Clay + Call",
        "Drafted email",
        "Needs your yes",
    ]
    assert draft.signal_context.generic_template == (
        "Hope you are having a great week! Want to see a demo?"
    )
    assert len(draft.signal_context.injected_signals) == 2
    assert draft.signal_context.injected_signals[0].chip_label == "Columbus DC lease"
    assert draft.signal_context.injected_signals[0].source_connector == "Clay"
