"""Each model's list price, keyed by model, and what one model call cost at it."""

from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from atlas.store.usage import Usage

_TOKENS_PER_RATE = 1_000_000

# The kinds of token a call is billed for: input neither read from nor written to the prompt
# cache, input read from it, input written to it, and everything generated.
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
    """A model's list price in USD per 1M tokens.

    A request sending more than `long_context_above` input tokens (cached and cache-write
    included) is billed whole at the long-context step: every input rate × `long_context_input`
    and the output rate × `long_context_output`. With `peak`, the rates are the peak ones and a
    call sent off-peak is billed at their off-peak share.
    """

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
        """One call's usage, priced at the rates in force when it was sent, `at`; without a
        time, at the listed (peak) rates, which an estimate made before a call uses so it never
        falls short. `input_tokens` excludes the cached and cache-write ones."""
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
        """What `usage` cost in USD for each kind of token billed; together, `bill`'s cost. A
        price with peak hours splits the cost billed in the listed rates' proportions."""
        costs: dict[Billing, Decimal] = self._costs(usage)
        listed = sum(costs.values(), Decimal(0))
        if self.peak and listed:
            share = Decimal(str(usage.cost_usd)) * _TOKENS_PER_RATE / listed
            costs = {kind: cost * share for kind, cost in costs.items()}
        return {kind: float(cost / _TOKENS_PER_RATE) for kind, cost in costs.items()}

    def _costs(self, usage: Usage) -> dict[Billing, Decimal]:
        """Each kind of token's cost in USD per `_TOKENS_PER_RATE`, at the call's step."""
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


# Kimi's rates, read 2026-10-24 (platform.kimi.ai/docs/guide/context-caching.md): K3.1's own table
# didn't render, so these are K3's ($15 output from Moonshot's K3 list price), flat with no
# long-context step; check them in Kimi's console before relying on costs.
_KIMI_K3 = Price(
    input=Decimal("3.00"),
    cached=Decimal("0.30"),
    cache_write=Decimal("3.00"),
    output=Decimal("15.00"),
    long_context_above=1_048_576,
    long_context_input=Decimal(1),
    long_context_output=Decimal(1),
)

# DeepSeek's peak rates, read 2026-10-25 (api-docs.deepseek.com/quick_start/pricing): peak is
# 01:00-04:00 and 06:00-10:00 UTC, Monday to Friday, every other hour half. Its off-peak Chinese
# public holidays are billed here at peak, so a cost is never less than what is charged. It
# reports no cache writes and charges nothing extra for them.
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

# OpenAI's list prices, read 2026-10-09 (.scratch/chat/spec.md, "Model and transport"). The
# configured model is in config/models.yaml; changing it needs only the new model's entry here.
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
    # The rollback model (config/models.yaml); rates and the same 272K step from old Atlas
    # ADR-1352, which read both models' pages on 2026-09-23.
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
    # The video Subagents' model (.scratch/grokbot-subagents/spec.md): $2.00 in and $12.00 out
    # per million tokens to 200K, $4.00 and $18.00 above, as third-party listings read it on
    # 2026-10-30 (benchlm.ai/google/api-pricing, pricepertoken.com); check ai.google.dev before
    # relying on it. Gemini lists no cache-write charge; its cached rate isn't taken here.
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
