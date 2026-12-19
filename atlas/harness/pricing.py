"""Each model's list price, keyed by model, and what one model call cost at it."""

from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from atlas.store.usage import Usage

_TOKENS_PER_RATE = 1_000_000

type Billing = Literal["uncached", "cached", "cache_write", "output"]


@dataclass(frozen=True)
class PeakHours:
    """When a price's listed rates apply: these UTC hours, [start, end), Monday to Friday. A call
    sent at any other time is billed at `off_peak` × every rate."""

    hours: tuple[tuple[int, int], ...]
    off_peak: Decimal

    def share(self, at: datetime) -> Decimal:
        utc = at.astimezone(UTC)
        weekday = utc.weekday() < 5
        if weekday and any(start <= utc.hour < end for start, end in self.hours):
            return Decimal(1)
        return self.off_peak


@dataclass(frozen=True)
class Price:
    """A model's list price in USD per 1M tokens."""

    input: Decimal
    cached: Decimal
    cache_write: Decimal
    output: Decimal
    long_context_above: int
    long_context_input: Decimal
    long_context_output: Decimal
    peak: PeakHours | None = None

    def bill(
        self,
        *,
        input_tokens: int,
        cached_tokens: int,
        cache_write_tokens: int,
        output_tokens: int,
        reasoning_tokens: int,
        at: datetime | None = None,
    ) -> Usage:
        """One call's usage, priced at the rates in force when it was sent, `at`; without a time, at
        the listed (peak) rates, which an estimate made before a call uses so it never falls short.
        `input_tokens` excludes the cached and cache-write ones."""
        usage = Usage(
            input_tokens=input_tokens,
            cached_tokens=cached_tokens,
            cache_write_tokens=cache_write_tokens,
            output_tokens=output_tokens,
            reasoning_tokens=reasoning_tokens,
        )
        share = self.peak.share(at) if self.peak and at else Decimal(1)
        cost = sum(self._costs(usage).values(), Decimal(0)) * share
        return replace(usage, cost_usd=float(cost / _TOKENS_PER_RATE))

    def parts(self, usage: Usage) -> dict[Billing, float]:
        """What `usage` cost in USD for each kind of token billed; together, `bill`'s cost."""
        costs: dict[Billing, Decimal] = self._costs(usage)
        listed = sum(costs.values(), Decimal(0))
        if self.peak and listed:
            share = Decimal(str(usage.cost_usd)) * _TOKENS_PER_RATE / listed
            costs = {kind: cost * share for kind, cost in costs.items()}
        return {kind: float(cost / _TOKENS_PER_RATE) for kind, cost in costs.items()}

    def _costs(self, usage: Usage) -> dict[Billing, Decimal]:
        input_step, output_step = self._steps(
            usage.input_tokens + usage.cached_tokens + usage.cache_write_tokens
        )
        return {
            "uncached": usage.input_tokens * self.input * input_step,
            "cached": usage.cached_tokens * self.cached * input_step,
            "cache_write": usage.cache_write_tokens * self.cache_write * input_step,
            "output": usage.output_tokens * self.output * output_step,
        }

    def _steps(self, sent: int) -> tuple[Decimal, Decimal]:
        if sent > self.long_context_above:
            return self.long_context_input, self.long_context_output
        return Decimal(1), Decimal(1)


# K3's list rates, flat (platform.kimi.ai/docs/guide/context-caching.md).
_KIMI_K3 = Price(
    input=Decimal("3.00"),
    cached=Decimal("0.30"),
    cache_write=Decimal("3.00"),
    output=Decimal("15.00"),
    long_context_above=1_048_576,
    long_context_input=Decimal(1),
    long_context_output=Decimal(1),
)

# DeepSeek's peak is 01:00-04:00 and 06:00-10:00 UTC on weekdays
# (api-docs.deepseek.com/quick_start/pricing).
_DEEPSEEK_FLASH = Price(
    input=Decimal("0.30"),
    cached=Decimal("0.006"),
    cache_write=Decimal("0.30"),
    output=Decimal("1.20"),
    long_context_above=1_048_576,
    long_context_input=Decimal(1),
    long_context_output=Decimal(1),
    peak=PeakHours(hours=((1, 4), (6, 10)), off_peak=Decimal("0.5")),
)

# OpenAI's list prices, read 2026-10-09.
PRICES: dict[str, Price] = {
    "gpt-6-luna": Price(
        input=Decimal("0.10"),
        cached=Decimal("0.01"),
        cache_write=Decimal("0.125"),
        output=Decimal("0.50"),
        long_context_above=272_000,
        long_context_input=Decimal(2),
        long_context_output=Decimal("1.5"),
    ),
    "gpt-5.6-luna": Price(
        input=Decimal("0.20"),
        cached=Decimal("0.02"),
        cache_write=Decimal("0.25"),
        output=Decimal("1.20"),
        long_context_above=272_000,
        long_context_input=Decimal(2),
        long_context_output=Decimal("1.5"),
    ),
    "kimi-k3.1-pro": _KIMI_K3,
    "kimi-k3.1-pro-highspeed": _KIMI_K3,
    "kimi-k3": _KIMI_K3,
    "deepseek-flash": _DEEPSEEK_FLASH,
    # The video Subagents' model (docs/specs/2026-11-01-subagents.md); rates from third-party
    # listings.
    "gemini-3.1-pro": Price(
        input=Decimal("2.00"),
        cached=Decimal("2.00"),
        cache_write=Decimal("2.00"),
        output=Decimal("12.00"),
        long_context_above=200_000,
        long_context_input=Decimal(2),
        long_context_output=Decimal("1.5"),
    ),
}


def price_of(model: str) -> Price:
    """The model's list price. A model without one raises, so no call is ever billed at zero."""
    price = PRICES.get(model)
    if price is None:
        raise ValueError(
            f"No list price for model {model!r}: add its rates to PRICES in {__name__}."
        )
    return price


def price_or(model: str, fallback: Price, *, allow_fallback: bool) -> Price:
    """`price_of(model)`, or `fallback` for custom override models when allowed."""
    if not allow_fallback:
        return price_of(model)
    return PRICES.get(model, fallback)
