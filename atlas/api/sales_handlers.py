"""Sales command center RPCs: `sales.summary` and `sales.campaigns_health`.

Derived directly from Atlas's existing Rolodex deals, campaigns, campaign events/bounces,
prospect lists, and pending approvals without creating a competing shadow CRM database.
"""

from __future__ import annotations

import datetime
import json
import sqlite3
from collections import defaultdict
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, cast

from atlas.api.contracts.sales import (
    DnsCheckState,
    HygieneKind,
    SalesCampaignMetric,
    SalesCampaignsHealth,
    SalesCampaignsHealthParams,
    SalesCampaignStatus,
    SalesCampaignTrajectory,
    SalesCurrencyRollup,
    SalesDealHygiene,
    SalesDealMixSlice,
    SalesDeliverability,
    SalesEnrichmentFunnel,
    SalesFunnelStage,
    SalesSendingInbox,
    SalesSequenceGuardWarning,
    SalesStageBucket,
    SalesStageTier,
    SalesSummary,
    SalesSummaryParams,
    SalesTrajectoryDay,
    SalesVelocityPoint,
)
from atlas.api.method_answers import rpc
from atlas.api.sales_deliverability import check_domain_dns, domain_of_address
from atlas.campaign_types import Campaign
from atlas.store import (
    campaign_progress,
    campaigns,
    connections,
    rolodex_pages,
    rolodex_people,
    sales_snapshots,
)
from atlas.store.connections import PROVIDER_NAMES
from atlas.store.rolodex_people import Deal

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_QUIET_DAYS = 12
_SENDING_PROVIDERS = frozenset({"google", "microsoft", "instantly"})
_STAGE_BUCKETS: tuple[tuple[SalesStageBucket, str, SalesStageTier], ...] = (
    ("leads", "Leads", 1),
    ("qualified", "Qualified", 2),
    ("proposal", "Proposal", 3),
    ("closing", "Closing", 4),
)
_CLOSING_TOKENS = (
    "closing",
    "close",
    "commit",
    "contract",
    "negotiation",
    "redline",
    "legal",
    "verbal",
    "signature",
    "decision",
)
_PROPOSAL_TOKENS = (
    "proposal",
    "quote",
    "pricing",
    "pilot",
    "poc",
    "eval",
    "evaluation",
    "demo",
    "scoping",
)
_QUALIFIED_TOKENS = (
    "qualified",
    "qualification",
    "discovery",
    "engaged",
    "meeting",
    "active",
    "sql",
)
_DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_CAMPAIGN_STATUSES: frozenset[str] = frozenset(
    {"draft", "running", "paused", "stopped", "completed"}
)


def classify_stage(
    stage: str | None, crm_stage: str | None = None
) -> tuple[SalesStageBucket, SalesStageTier]:
    """Dynamically normalize any Rolodex or CRM stage label into one of the 4 funnel buckets."""
    combined = f"{crm_stage or ''} {stage or ''}".strip().lower()
    if any(token in combined for token in _CLOSING_TOKENS):
        return "closing", 4
    if any(token in combined for token in _PROPOSAL_TOKENS):
        return "proposal", 3
    if any(token in combined for token in _QUALIFIED_TOKENS):
        return "qualified", 2
    return "leads", 1


def _currency_of(deal: Deal) -> str:
    raw = (deal.currency or "USD").strip().upper()
    return raw or "USD"


def _normalize_company(value: str) -> str:
    cleaned = value.strip().lower()
    for suffix in (" inc.", " inc", " llc", " ltd.", " ltd", " corp.", " corp", " co."):
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)].strip()
    return cleaned


def _stage_label(deal: Deal) -> str:
    raw = (deal.crm_stage or deal.stage or "lead").strip()
    return raw.replace("_", " ").replace("-", " ").title()


def _deal_hygiene(
    open_deals: Sequence[Deal],
    people: Sequence[rolodex_pages.IndexedPage],
    today: datetime.date,
) -> list[SalesDealHygiene]:
    items: list[SalesDealHygiene] = []
    for deal in open_deals:
        _, tier = classify_stage(deal.stage, deal.crm_stage)
        flags: list[HygieneKind] = []
        past_due_days: int | None = None
        if deal.close is not None and deal.close < today:
            past_due_days = (today - deal.close).days
            flags.append("past_due")

        days_quiet: int | None = None
        touched = rolodex_people.last_in_touch(deal, people)
        if touched is not None:
            _, day = touched
            days = (today - day).days
            if days >= _QUIET_DAYS:
                days_quiet = days
                flags.append("gone_quiet")

        if not (deal.next_step or "").strip():
            flags.append("no_next_step")
        if deal.amount is None or deal.amount <= 0:
            flags.append("no_amount")

        items.append(
            SalesDealHygiene(
                deal_key=deal.key,
                stage_tier=tier,
                flags=flags,
                days_quiet=days_quiet,
                past_due_days=past_due_days,
            )
        )
    return items


def _record_guard_hit(
    hits: dict[str, list[str]], company_norm: str, label: str, deals_by_company: dict[str, Deal]
) -> None:
    cleaned = label.strip()
    if company_norm in deals_by_company and cleaned and cleaned not in hits[company_norm]:
        hits[company_norm].append(cleaned)


def _pending_email_recipients(raw_payload: object) -> list[str]:
    try:
        payload = json.loads(str(raw_payload))
    except ValueError:
        return []
    if not isinstance(payload, dict):
        return []
    raw_to = cast(dict[str, Any], payload).get("to")
    if not isinstance(raw_to, list):
        return []
    return [r for r in cast(list[object], raw_to) if isinstance(r, str)]


def _page_company_norm(recipient: str) -> tuple[str, str] | None:
    page = rolodex_people.page_for_address(recipient)
    if page is None:
        return None
    co = str(page.top.get("company_name") or page.top.get("company") or "")
    if co.startswith("companies/"):
        co = co.removeprefix("companies/").replace("-", " ")
    return _normalize_company(co), page.name or recipient


def _sequence_guard(
    database: sqlite3.Connection,
    open_deals: Sequence[Deal],
) -> list[SalesSequenceGuardWarning]:
    """Flag cold prospects or pending outbound emails overlapping an active open deal."""
    deals_by_company = {
        key: deal for deal in open_deals if (key := _normalize_company(deal.company_name))
    }
    if not deals_by_company:
        return []

    hits: dict[str, list[str]] = defaultdict(list)
    for name, company in database.execute(
        "SELECT name, company FROM prospect_rows WHERE company != ''"
    ).fetchall():
        _record_guard_hit(hits, _normalize_company(str(company)), str(name or ""), deals_by_company)

    for (raw_payload,) in database.execute(
        "SELECT payload FROM approvals WHERE kind = 'email.send' AND status = 'pending'"
    ).fetchall():
        for recipient in _pending_email_recipients(raw_payload):
            matched = _page_company_norm(recipient)
            if matched is not None:
                _record_guard_hit(hits, matched[0], matched[1], deals_by_company)

    warnings = [
        SalesSequenceGuardWarning(
            company=deals_by_company[norm].company_name,
            deal_key=deals_by_company[norm].key,
            deal_stage=_stage_label(deals_by_company[norm]),
            prospect_count=len(names),
            sample_names=names[:3],
        )
        for norm, names in hits.items()
    ]
    warnings.sort(key=lambda w: (-w.prospect_count, w.company.lower()))
    return warnings


def _currency_rollups(active_deals: Sequence[Deal]) -> list[SalesCurrencyRollup]:
    by_currency: dict[str, dict[str, float | int]] = {}
    for deal in active_deals:
        cur = _currency_of(deal)
        entry = by_currency.setdefault(
            cur,
            {"in_play": 0.0, "count": 0, "closing_amt": 0.0, "closing_count": 0},
        )
        amt = float(deal.amount) if deal.amount and deal.amount > 0 else 0.0
        entry["in_play"] = float(entry["in_play"]) + amt
        entry["count"] = int(entry["count"]) + 1
        bucket, _ = classify_stage(deal.stage, deal.crm_stage)
        if bucket == "closing":
            entry["closing_amt"] = float(entry["closing_amt"]) + amt
            entry["closing_count"] = int(entry["closing_count"]) + 1

    return [
        SalesCurrencyRollup(
            currency=cur,
            in_play_amount=round(float(vals["in_play"]), 2),
            open_deal_count=int(vals["count"]),
            closing_amount=round(float(vals["closing_amt"]), 2),
            closing_deal_count=int(vals["closing_count"]),
        )
        for cur, vals in sorted(
            by_currency.items(),
            key=lambda item: (-float(item[1]["in_play"]), -int(item[1]["count"]), item[0]),
        )
    ]


def _funnel_stages(
    active_deals: Sequence[Deal], primary_currency: str | None
) -> list[SalesFunnelStage]:
    if not active_deals:
        return []
    scoped = (
        [d for d in active_deals if _currency_of(d) == primary_currency]
        if primary_currency
        else list(active_deals)
    )
    bucket_counts: dict[SalesStageBucket, int] = {b: 0 for b, _, _ in _STAGE_BUCKETS}
    bucket_amounts: dict[SalesStageBucket, float] = {b: 0.0 for b, _, _ in _STAGE_BUCKETS}
    bucket_sources: dict[SalesStageBucket, list[str]] = {b: [] for b, _, _ in _STAGE_BUCKETS}
    for deal in scoped:
        bucket, _ = classify_stage(deal.stage, deal.crm_stage)
        bucket_counts[bucket] += 1
        if deal.amount and deal.amount > 0:
            bucket_amounts[bucket] += float(deal.amount)
        label = _stage_label(deal)
        if label not in bucket_sources[bucket]:
            bucket_sources[bucket].append(label)

    max_count = max(bucket_counts.values()) if bucket_counts else 0
    return [
        SalesFunnelStage(
            id=bucket_id,
            label=bucket_label,
            count=bucket_counts[bucket_id],
            amount=round(bucket_amounts[bucket_id], 2),
            currency=primary_currency,
            share_pct=round((bucket_counts[bucket_id] / max_count) * 100.0, 1)
            if max_count > 0
            else 0.0,
            source_stages=bucket_sources[bucket_id],
        )
        for bucket_id, bucket_label, _ in _STAGE_BUCKETS
    ]


def _deal_mix(
    active_deals: Sequence[Deal], primary_currency: str | None
) -> list[SalesDealMixSlice]:
    if not primary_currency:
        return []
    by_account: dict[str, tuple[str, float, int]] = {}
    for deal in active_deals:
        if _currency_of(deal) != primary_currency or not deal.amount or deal.amount <= 0:
            continue
        key = deal.company or deal.company_name
        prev_label, prev_amt, prev_cnt = by_account.get(key, (deal.company_name, 0.0, 0))
        by_account[key] = (prev_label, prev_amt + float(deal.amount), prev_cnt + 1)
    total_mix = sum(amt for _, amt, _ in by_account.values())
    if total_mix <= 0:
        return []

    ranked = sorted(by_account.items(), key=lambda item: (-item[1][1], item[1][0].lower()))
    slices = [
        SalesDealMixSlice(
            key=key,
            label=label,
            amount=round(amt, 2),
            currency=primary_currency,
            share_pct=round((amt / total_mix) * 100.0, 1),
            deal_count=cnt,
        )
        for key, (label, amt, cnt) in ranked[:4]
    ]
    if ranked[4:]:
        other_amt = sum(amt for _, (_, amt, _) in ranked[4:])
        other_cnt = sum(cnt for _, (_, _, cnt) in ranked[4:])
        slices.append(
            SalesDealMixSlice(
                key="__other__",
                label="Other accounts",
                amount=round(other_amt, 2),
                currency=primary_currency,
                share_pct=round((other_amt / total_mix) * 100.0, 1),
                deal_count=other_cnt,
            )
        )
    return slices


def _velocity_series(
    database: sqlite3.Connection, primary_currency: str | None
) -> tuple[list[SalesVelocityPoint], float | None]:
    if not primary_currency:
        return [], None
    snaps = sales_snapshots.recent_weeks(database, primary_currency, limit=8)
    points = [
        SalesVelocityPoint(
            week_key=snap.week_key,
            label=f"W{idx}",
            total_amount=round(snap.total_amount, 2),
            deal_count=snap.deal_count,
            closing_amount=round(snap.closing_amount, 2),
            closing_count=snap.closing_count,
        )
        for idx, snap in enumerate(snaps, start=1)
    ]
    velocity_pct: float | None = None
    if len(snaps) >= 2 and snaps[0].total_amount > 0:
        delta = (snaps[-1].total_amount - snaps[0].total_amount) / snaps[0].total_amount
        velocity_pct = round(delta * 100.0, 1)
    return points, velocity_pct


def _enrichment_funnel(
    database: sqlite3.Connection,
    replies_booked: int,
    primary_rollup: SalesCurrencyRollup | None,
) -> SalesEnrichmentFunnel | None:
    enriched_row = database.execute("SELECT COUNT(*) FROM prospect_rows").fetchone()
    enriched = int(enriched_row[0]) if enriched_row else 0
    sent_msgs_row = database.execute("SELECT COUNT(*) FROM campaign_messages").fetchone()
    sent_msgs = int(sent_msgs_row[0]) if sent_msgs_row else 0
    pending_row = database.execute(
        "SELECT COUNT(*) FROM approvals WHERE kind = 'email.send' AND status = 'pending'"
    ).fetchone()
    personalized = sent_msgs + (int(pending_row[0]) if pending_row else 0)
    if enriched == 0 and sent_msgs == 0 and replies_booked == 0:
        return None
    reply_rate = round((replies_booked / personalized) * 100.0, 1) if personalized > 0 else None
    return SalesEnrichmentFunnel(
        enriched=enriched,
        personalized=personalized,
        replied=replies_booked,
        reply_rate_pct=reply_rate,
        staged_amount=primary_rollup.in_play_amount if primary_rollup else None,
        staged_currency=primary_rollup.currency if primary_rollup else None,
    )


def build_sales_summary(
    database: sqlite3.Connection,
    *,
    now_dt: datetime.datetime,
    open_deals: Sequence[Deal] | None = None,
    people: Sequence[rolodex_pages.IndexedPage] | None = None,
) -> SalesSummary:
    """Compute the full `sales.summary` payload purely from local stores."""
    today = now_dt.date()
    now_ts = now_dt.timestamp()
    all_deals = list(rolodex_people.deals()) if open_deals is None else list(open_deals)
    active_deals = [deal for deal in all_deals if deal.open]
    listed_people = rolodex_pages.listed("person") if people is None else list(people)

    all_campaigns = campaigns.list_campaigns(database)
    active_campaign_count = sum(1 for c in all_campaigns if c.status in {"running", "draft"})
    replies_row = database.execute(
        "SELECT COUNT(*) FROM campaign_events WHERE kind = 'reply'"
    ).fetchone()
    replies_booked = int(replies_row[0]) if replies_row else 0

    currencies = _currency_rollups(active_deals)
    primary_currency = currencies[0].currency if currencies else None

    week_key = sales_snapshots.week_key_for(today)
    for rollup in currencies:
        if rollup.open_deal_count > 0:
            sales_snapshots.upsert_week(
                database,
                sales_snapshots.PipelineSnapshot(
                    week_key=week_key,
                    currency=rollup.currency,
                    total_amount=rollup.in_play_amount,
                    deal_count=rollup.open_deal_count,
                    closing_amount=rollup.closing_amount,
                    closing_count=rollup.closing_deal_count,
                    updated_at=now_ts,
                ),
            )

    velocity, velocity_pct = _velocity_series(database, primary_currency)
    return SalesSummary(
        primary_currency=primary_currency,
        currencies=currencies,
        active_campaigns=active_campaign_count,
        replies_booked=replies_booked,
        funnel=_funnel_stages(active_deals, primary_currency),
        deal_mix=_deal_mix(active_deals, primary_currency),
        velocity=velocity,
        velocity_pct=velocity_pct,
        enrichment=_enrichment_funnel(
            database, replies_booked, currencies[0] if currencies else None
        ),
        deal_hygiene=_deal_hygiene(active_deals, listed_people, today),
        sequence_guard=_sequence_guard(database, active_deals),
    )


def _campaign_metrics(
    database: sqlite3.Connection, all_campaigns: Sequence[Campaign]
) -> list[SalesCampaignMetric]:
    bounce_by_campaign = {
        str(row[0]): int(row[1])
        for row in database.execute(
            "SELECT campaign_id, COUNT(*) FROM campaign_events WHERE kind = 'bounce' "
            "GROUP BY campaign_id"
        ).fetchall()
    }
    metrics: list[SalesCampaignMetric] = []
    for campaign in all_campaigns:
        prog = campaign_progress.summary(database, campaign.plan, campaign.id)
        sent_n = int(prog.sent or 0)
        replied_n = int(prog.replied or 0)
        status: SalesCampaignStatus = (
            cast(SalesCampaignStatus, campaign.status)
            if campaign.status in _CAMPAIGN_STATUSES
            else "draft"
        )
        metrics.append(
            SalesCampaignMetric(
                campaign_id=campaign.id,
                name=campaign.plan.name,
                status=status,
                people=int(prog.people or 0),
                sent=sent_n,
                replied=replied_n,
                bounced=bounce_by_campaign.get(campaign.id, 0),
                reply_rate_pct=round((replied_n / sent_n) * 100.0, 1) if sent_n > 0 else None,
            )
        )
    return metrics


def _reply_trajectory(
    database: sqlite3.Connection,
    all_campaigns: Sequence[Campaign],
    today: datetime.date,
) -> list[SalesCampaignTrajectory]:
    window_days = [today - datetime.timedelta(days=offset) for offset in range(6, -1, -1)]
    window_start_ts = datetime.datetime.combine(
        window_days[0], datetime.time.min, tzinfo=datetime.UTC
    ).timestamp()

    sent_by_camp_day: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for camp_id, created_at in database.execute(
        "SELECT campaign_id, created_at FROM campaign_messages WHERE created_at >= ?",
        (window_start_ts,),
    ).fetchall():
        day_iso = datetime.datetime.fromtimestamp(float(created_at), tz=datetime.UTC).date()
        sent_by_camp_day[str(camp_id)][day_iso.isoformat()] += 1

    replied_by_camp_day: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for camp_id, observed_at in database.execute(
        "SELECT campaign_id, observed_at FROM campaign_events "
        "WHERE kind = 'reply' AND observed_at >= ?",
        (window_start_ts,),
    ).fetchall():
        day_iso = datetime.datetime.fromtimestamp(float(observed_at), tz=datetime.UTC).date()
        replied_by_camp_day[str(camp_id)][day_iso.isoformat()] += 1

    trajectory: list[SalesCampaignTrajectory] = []
    for campaign in all_campaigns[:4]:
        c_sent = sent_by_camp_day.get(campaign.id, {})
        c_replied = replied_by_camp_day.get(campaign.id, {})
        if not c_sent and not c_replied:
            continue
        days: list[SalesTrajectoryDay] = []
        cum_sent = 0
        cum_replied = 0
        for day in window_days:
            iso = day.isoformat()
            s = c_sent.get(iso, 0)
            r = c_replied.get(iso, 0)
            cum_sent += s
            cum_replied += r
            rate = round((cum_replied / cum_sent) * 100.0, 1) if cum_sent > 0 else 0.0
            days.append(
                SalesTrajectoryDay(
                    day_iso=iso,
                    label=_DAY_NAMES[day.weekday()],
                    sent=s,
                    replied=r,
                    reply_rate_pct=rate,
                )
            )
        trajectory.append(
            SalesCampaignTrajectory(campaign_id=campaign.id, name=campaign.plan.name, days=days)
        )
    return trajectory


async def _deliverability(
    database: sqlite3.Connection, *, now_ts: float, check_dns: bool
) -> SalesDeliverability:
    total_sent_row = database.execute("SELECT COUNT(*) FROM campaign_messages").fetchone()
    total_sent = int(total_sent_row[0]) if total_sent_row else 0
    total_bounced_row = database.execute(
        "SELECT COUNT(*) FROM campaign_events WHERE kind = 'bounce'"
    ).fetchone()
    total_bounced = int(total_bounced_row[0]) if total_bounced_row else 0
    blocked_row = database.execute("SELECT COUNT(*) FROM campaign_bounced_addresses").fetchone()
    blocked_bounces = int(blocked_row[0]) if blocked_row else 0

    bounce_rate: float | None = None
    health_score: float | None = None
    if total_sent > 0:
        bounce_rate = round((total_bounced / total_sent) * 100.0, 1)
        health_score = round(max(0.0, 100.0 - bounce_rate), 1)

    inboxes: list[SalesSendingInbox] = []
    primary_domain: str | None = None
    for conn in connections.list_connections(database):
        if conn.provider not in _SENDING_PROVIDERS:
            continue
        account = conn.address or ""
        inboxes.append(
            SalesSendingInbox(
                connection_id=conn.id,
                provider=conn.provider,
                label=PROVIDER_NAMES.get(conn.provider, conn.provider.title()),
                account=account,
            )
        )
        if primary_domain is None:
            primary_domain = domain_of_address(account)

    spf: DnsCheckState = "not_checked"
    dkim: DnsCheckState = "not_checked"
    dmarc: DnsCheckState = "not_checked"
    if check_dns and primary_domain is not None:
        dns = await check_domain_dns(primary_domain, now=now_ts)
        spf, dkim, dmarc = dns.spf, dns.dkim, dns.dmarc

    return SalesDeliverability(
        domain=primary_domain,
        health_score_pct=health_score,
        total_sent=total_sent,
        total_bounced=total_bounced,
        bounce_rate_pct=bounce_rate,
        blocked_bounces=blocked_bounces,
        spf=spf,
        dkim=dkim,
        dmarc=dmarc,
        inboxes=inboxes,
    )


async def build_campaigns_health(
    database: sqlite3.Connection,
    *,
    now_dt: datetime.datetime,
    check_dns: bool = True,
) -> SalesCampaignsHealth:
    """Compute campaign reply rates, 7-day rolling reply trajectory, and deliverability health."""
    all_campaigns = campaigns.list_campaigns(database)
    return SalesCampaignsHealth(
        campaigns=_campaign_metrics(database, all_campaigns),
        trajectory=_reply_trajectory(database, all_campaigns, now_dt.date()),
        deliverability=await _deliverability(
            database, now_ts=now_dt.timestamp(), check_dns=check_dns
        ),
    )


async def summary(connection: RpcConnection, _params: SalesSummaryParams) -> SalesSummary:
    return build_sales_summary(connection.database, now_dt=connection.accounts.clock())


async def campaigns_health(
    connection: RpcConnection, params: SalesCampaignsHealthParams
) -> SalesCampaignsHealth:
    return await build_campaigns_health(
        connection.database,
        now_dt=connection.accounts.clock(),
        check_dns=params.check_dns,
    )


SALES_ANSWERS = (
    rpc(
        "sales.summary",
        summary,
        (
            "Live Sales command center rollup derived from Rolodex open deals, campaigns, "
            "prospect lists, and pending approvals: per-currency KPIs, 4-stage pipeline funnel, "
            "deal mix breakdown, weekly velocity snapshots, enrichment conversion, deal hygiene, "
            "and CRM sequence guard overlap warnings."
        ),
    ),
    rpc(
        "sales.campaigns_health",
        campaigns_health,
        (
            "Campaign reply rates, 7-day rolling reply trajectory, and deliverability/domain "
            "health derived from campaign messages, campaign events, bounced addresses, sending "
            "connections, and cached non-blocking DNS TXT checks."
        ),
    ),
)
