"""A call's cost split by the kind of token billed adds up to what it was billed."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from atlas.harness.pricing import price_of


@pytest.mark.parametrize("sent", [10_000, 300_000])
def test_a_calls_cost_by_billing_type_adds_up_to_its_bill(sent: int) -> None:
    price = price_of("gpt-6-luna")
    usage = price.bill(
        input_tokens=sent // 10,
        cached_tokens=sent * 8 // 10,
        cache_write_tokens=sent // 10,
        output_tokens=2_000,
        reasoning_tokens=1_500,
    )

    parts = price.parts(usage)

    assert sum(parts.values()) == pytest.approx(usage.cost_usd)
    assert parts["cached"] == pytest.approx(
        sent * 8 // 10 * 0.01 / 1e6 * (2 if sent > 272_000 else 1)
    )


def _deepseek_cost(at: datetime | None) -> float:
    return (
        price_of("deepseek-flash")
        .bill(
            input_tokens=1_000_000,
            cached_tokens=1_000_000,
            cache_write_tokens=0,
            output_tokens=1_000_000,
            reasoning_tokens=0,
            at=at,
        )
        .cost_usd
    )


# api-docs.deepseek.com/quick_start/pricing, read 2026-10-25: per 1M tokens at peak, input $0.30,
# cache hit $0.006, output $1.20; peak is 01:00-04:00 and 06:00-10:00 UTC on weekdays, off-peak
# half. 2026-10-27 is a Tuesday, 2026-10-31 a Saturday.
PEAK = 0.30 + 0.006 + 1.20


@pytest.mark.parametrize(
    ("at", "cost"),
    [
        (datetime(2026, 10, 27, 1, 0, tzinfo=UTC), PEAK),
        (datetime(2026, 10, 27, 3, 59, tzinfo=UTC), PEAK),
        (datetime(2026, 10, 27, 4, 0, tzinfo=UTC), PEAK / 2),
        (datetime(2026, 10, 27, 5, 59, tzinfo=UTC), PEAK / 2),
        (datetime(2026, 10, 27, 6, 0, tzinfo=UTC), PEAK),
        (datetime(2026, 10, 27, 9, 59, tzinfo=UTC), PEAK),
        (datetime(2026, 10, 27, 10, 0, tzinfo=UTC), PEAK / 2),
        (datetime(2026, 10, 27, 0, 59, tzinfo=UTC), PEAK / 2),
        (datetime(2026, 10, 31, 2, 0, tzinfo=UTC), PEAK / 2),
        # 07:30 in India on a Tuesday is 02:00 UTC: peak.
        (datetime(2026, 10, 27, 7, 30, tzinfo=timezone(timedelta(hours=5, minutes=30))), PEAK),
    ],
)
def test_deepseek_bills_a_call_at_the_rate_in_force_when_it_was_sent(
    at: datetime, cost: float
) -> None:
    assert _deepseek_cost(at) == pytest.approx(cost)


def test_a_call_billed_with_no_time_is_billed_at_peak_so_estimates_never_fall_short() -> None:
    assert _deepseek_cost(None) == pytest.approx(PEAK)


def test_lunas_price_is_the_same_at_every_hour() -> None:
    price = price_of("gpt-6-luna")
    bills = [
        price.bill(
            input_tokens=100_000,
            cached_tokens=100_000,
            cache_write_tokens=0,
            output_tokens=10_000,
            reasoning_tokens=0,
            at=at,
        ).cost_usd
        for at in (datetime(2026, 10, 27, 2, tzinfo=UTC), datetime(2026, 10, 31, 2, tzinfo=UTC))
    ]
    # $0.10, $0.01 and $0.50 per 1M input, cached and output tokens.
    assert bills == pytest.approx([0.016, 0.016])


def test_an_off_peak_calls_cost_by_billing_type_adds_up_to_what_it_was_billed() -> None:
    price = price_of("deepseek-flash")
    usage = price.bill(
        input_tokens=1_000,
        cached_tokens=9_000,
        cache_write_tokens=0,
        output_tokens=500,
        reasoning_tokens=200,
        at=datetime(2026, 10, 31, 2, tzinfo=UTC),
    )

    assert sum(price.parts(usage).values()) == pytest.approx(usage.cost_usd)
