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


def _sequence_guard(
    database: sqlite3.Connection,
    open_deals: Sequence[Deal],
) -> list[SalesSequenceGuardWarning]:
    """Flag cold prospects or pending outbound emails overlapping an active open deal."""
    if not open_deals:
        return []
    deals_by_company: dict[str, Deal] = {}
    for deal in open_deals:
        key = _normalize_company(deal.company_name)
        if key and key not in deals_by_company:
            deals_by_company[key] = deal
    if not deals_by_company:
        return []

    hits: dict[str, list[str]] = defaultdict(list)
    prospect_rows = database.execute(
        "SELECT name, company FROM prospect_rows WHERE company != ''"
    ).fetchall()
    for name, company in prospect_rows:
        norm = _normalize_company(str(company))
        if norm in deals_by_company:
            label = str(name or "").strip()
            if label and label not in hits[norm]:
                hits[norm].append(label)

    pending_emails = database.execute(
        "SELECT payload FROM approvals WHERE kind = 'email.send' AND status = 'pending'"
    ).fetchall()
    for (raw_payload,) in pending_emails:
        try:
            payload = json.loads(str(raw_payload))
        except ValueError:
            continue
        if not isinstance(payload, dict):
            continue
        raw_to = cast(dict[str, Any], payload).get("to")
        if not isinstance(raw_to, list):
            continue
        for recipient in cast(list[object], raw_to):
            if not isinstance(recipient, str):
                continue
            page = rolodex_people.page_for_address(recipient)
            if page is None:
                continue
            co = str(page.top.get("company_name") or page.top.get("company") or "")
            if co.startswith("companies/"):
                co = co.removeprefix("companies/").replace("-", " ")
            norm = _normalize_company(co)
            if norm in deals_by_company:
                label = page.name or recipient
                if label not in hits[norm]:
                    hits[norm].append(label)

    warnings: list[SalesSequenceGuardWarning] = []
    for norm, names in hits.items():
        deal = deals_by_company[norm]
        warnings.append(
            SalesSequenceGuardWarning(
                company=deal.company_name,
                deal_key=deal.key,
                deal_stage=_stage_label(deal),
                prospect_count=len(names),
                sample_names=names[:3],
            )
        )
    warnings.sort(key=lambda w: (-w.prospect_count, w.company.lower()))
    return warnings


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

    # Per-currency rollups (never naively summing mixed currencies)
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

    currencies = [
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
    primary_currency = currencies[0].currency if currencies else None

    # Record weekly snapshot for each active currency with open deals
    week_key = sales_snapshots.week_key_for(today)
    for rollup in currencies:
        if rollup.open_deal_count > 0:
            sales_snapshots.upsert_week(
                database,
                week_key=week_key,
                currency=rollup.currency,
                total_amount=rollup.in_play_amount,
                deal_count=rollup.open_deal_count,
                closing_amount=rollup.closing_amount,
                closing_count=rollup.closing_deal_count,
                now=now_ts,
            )

    # 4-stage pipeline funnel scoped to primary currency for amounts.
    funnel: list[SalesFunnelStage] = []
    if active_deals:
        scoped = (
            [d for d in active_deals if _currency_of(d) == primary_currency]
            if primary_currency
            else active_deals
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
        for bucket_id, bucket_label, _ in _STAGE_BUCKETS:
            cnt = bucket_counts[bucket_id]
            share = round((cnt / max_count) * 100.0, 1) if max_count > 0 else 0.0
            funnel.append(
                SalesFunnelStage(
                    id=bucket_id,
                    label=bucket_label,
                    count=cnt,
                    amount=round(bucket_amounts[bucket_id], 2),
                    currency=primary_currency,
                    share_pct=share,
                    source_stages=bucket_sources[bucket_id],
                )
            )

    # Deal Mix Breakdown (top 4 accounts + Other for primary currency)
    deal_mix: list[SalesDealMixSlice] = []
    if primary_currency:
        by_account: dict[str, tuple[str, float, int]] = {}
        for deal in active_deals:
            if _currency_of(deal) != primary_currency or not deal.amount or deal.amount <= 0:
                continue
            key = deal.company or deal.company_name
            prev_label, prev_amt, prev_cnt = by_account.get(key, (deal.company_name, 0.0, 0))
            by_account[key] = (prev_label, prev_amt + float(deal.amount), prev_cnt + 1)
        total_mix = sum(amt for _, amt, _ in by_account.values())
        if total_mix > 0:
            ranked = sorted(by_account.items(), key=lambda item: (-item[1][1], item[1][0].lower()))
            top = ranked[:4]
            rest = ranked[4:]
            for key, (label, amt, cnt) in top:
                deal_mix.append(
                    SalesDealMixSlice(
                        key=key,
                        label=label,
                        amount=round(amt, 2),
                        currency=primary_currency,
                        share_pct=round((amt / total_mix) * 100.0, 1),
                        deal_count=cnt,
                    )
                )
            if rest:
                other_amt = sum(amt for _, (_, amt, _) in rest)
                other_cnt = sum(cnt for _, (_, _, cnt) in rest)
                deal_mix.append(
                    SalesDealMixSlice(
                        key="__other__",
                        label="Other accounts",
                        amount=round(other_amt, 2),
                        currency=primary_currency,
                        share_pct=round((other_amt / total_mix) * 100.0, 1),
                        deal_count=other_cnt,
                    )
                )

    # Weekly Pipeline Velocity (real snapshots only; velocity_pct only when >=2 snapshots)
    velocity: list[SalesVelocityPoint] = []
    velocity_pct: float | None = None
    if primary_currency:
        snaps = sales_snapshots.recent_weeks(database, primary_currency, limit=8)
        for idx, snap in enumerate(snaps, start=1):
            velocity.append(
                SalesVelocityPoint(
                    week_key=snap.week_key,
                    label=f"W{idx}",
                    total_amount=round(snap.total_amount, 2),
                    deal_count=snap.deal_count,
                    closing_amount=round(snap.closing_amount, 2),
                    closing_count=snap.closing_count,
                )
            )
        if len(snaps) >= 2 and snaps[0].total_amount > 0:
            delta = (
                (snaps[-1].total_amount - snaps[0].total_amount) / snaps[0].total_amount
            ) * 100.0
            velocity_pct = round(delta, 1)

    # Enrichment-to-Pipeline Funnel (only when prospect rows or campaigns exist)
    enriched_row = database.execute("SELECT COUNT(*) FROM prospect_rows").fetchone()
    enriched = int(enriched_row[0]) if enriched_row else 0
    sent_msgs_row = database.execute("SELECT COUNT(*) FROM campaign_messages").fetchone()
    sent_msgs = int(sent_msgs_row[0]) if sent_msgs_row else 0
    pending_outreach_row = database.execute(
        "SELECT COUNT(*) FROM approvals WHERE kind = 'email.send' AND status = 'pending'"
    ).fetchone()
    pending_outreach = int(pending_outreach_row[0]) if pending_outreach_row else 0
    personalized = sent_msgs + pending_outreach
    enrichment: SalesEnrichmentFunnel | None = None
    if enriched > 0 or sent_msgs > 0 or replies_booked > 0:
        primary_rollup = currencies[0] if currencies else None
        reply_rate = round((replies_booked / personalized) * 100.0, 1) if personalized > 0 else None
        enrichment = SalesEnrichmentFunnel(
            enriched=enriched,
            personalized=personalized,
            replied=replies_booked,
            reply_rate_pct=reply_rate,
            staged_amount=primary_rollup.in_play_amount if primary_rollup else None,
            staged_currency=primary_rollup.currency if primary_rollup else None,
        )

    return SalesSummary(
        primary_currency=primary_currency,
        currencies=currencies,
        active_campaigns=active_campaign_count,
        replies_booked=replies_booked,
        funnel=funnel,
        deal_mix=deal_mix,
        velocity=velocity,
        velocity_pct=velocity_pct,
        enrichment=enrichment,
        deal_hygiene=_deal_hygiene(active_deals, listed_people, today),
        sequence_guard=_sequence_guard(database, active_deals),
    )


async def build_campaigns_health(
    database: sqlite3.Connection,
    *,
    now_dt: datetime.datetime,
    check_dns: bool = True,
) -> SalesCampaignsHealth:
    """Compute campaign reply rates, 7-day rolling reply trajectory, and deliverability health."""
    today = now_dt.date()
    now_ts = now_dt.timestamp()
    all_campaigns = campaigns.list_campaigns(database)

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
        people_n = int(prog.people or 0)
        sent_n = int(prog.sent or 0)
        replied_n = int(prog.replied or 0)
        bounced_n = bounce_by_campaign.get(campaign.id, 0)
        rate = round((replied_n / sent_n) * 100.0, 1) if sent_n > 0 else None
        metrics.append(
            SalesCampaignMetric(
                campaign_id=campaign.id,
                name=campaign.plan.name,
                status=campaign.status,
                people=people_n,
                sent=sent_n,
                replied=replied_n,
                bounced=bounced_n,
                reply_rate_pct=rate,
            )
        )

    # 7-day rolling reply trajectory across campaigns with recent activity
    window_days = [today - datetime.timedelta(days=offset) for offset in range(6, -1, -1)]
    window_start_ts = datetime.datetime.combine(
        window_days[0], datetime.time.min, tzinfo=datetime.UTC
    ).timestamp()

    sent_by_camp_day: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for camp_id, created_at in database.execute(
        "SELECT campaign_id, created_at FROM campaign_messages WHERE created_at >= ?",
        (window_start_ts,),
    ).fetchall():
        day_iso = (
            datetime.datetime.fromtimestamp(float(created_at), tz=datetime.UTC).date().isoformat()
        )
        sent_by_camp_day[str(camp_id)][day_iso] += 1

    replied_by_camp_day: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for camp_id, observed_at in database.execute(
        "SELECT campaign_id, observed_at FROM campaign_events "
        "WHERE kind = 'reply' AND observed_at >= ?",
        (window_start_ts,),
    ).fetchall():
        day_iso = (
            datetime.datetime.fromtimestamp(float(observed_at), tz=datetime.UTC).date().isoformat()
        )
        replied_by_camp_day[str(camp_id)][day_iso] += 1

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
            SalesCampaignTrajectory(
                campaign_id=campaign.id,
                name=campaign.plan.name,
                days=days,
            )
        )

    # Deliverability & domain health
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

    return SalesCampaignsHealth(
        campaigns=metrics,
        trajectory=trajectory,
        deliverability=SalesDeliverability(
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
