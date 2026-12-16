"""Thread-safe budget guardrails and empirical metrics for RLM runs."""

import threading
from dataclasses import dataclass, field
from typing import Literal

from atlas.store.usage import Usage

type RlmSubcallKind = Literal["llm_query", "rlm_query"]


@dataclass(frozen=True)
class RlmSubcallRecord:
    """Telemetry for a single sub-LM or recursive child RLM call."""

    kind: RlmSubcallKind
    depth: int
    model: str
    prompt_chars: int
    response_chars: int
    usage: Usage
    elapsed_ms: float
    error: str | None = None


@dataclass
class RlmBudget:
    """Thread-safe shared resource guardrails across a run's entire recursion tree."""

    max_subcalls: int
    max_cost_usd: float
    max_depth: int
    max_concurrency: int
    _lock: threading.Lock = field(default_factory=threading.Lock)
    subcalls_used: int = 0
    recursive_calls: int = 0
    max_depth_reached: int = 0
    total_usage: Usage = field(default_factory=Usage)
    records: list[RlmSubcallRecord] = field(default_factory=list[RlmSubcallRecord])

    def reserve_call(self, *, depth: int, recursive: bool = False) -> str | None:
        """Reserve one sub-LM slot or return an error string if a guardrail is hit."""
        with self._lock:
            if self.subcalls_used >= self.max_subcalls:
                return (
                    f"RLM subcall budget reached ({self.max_subcalls} calls). "
                    "Synthesize from data already collected in your REPL variables."
                )
            if self.total_usage.cost_usd >= self.max_cost_usd:
                return (
                    f"RLM subcall cost cap reached (${self.total_usage.cost_usd:.4f} / "
                    f"${self.max_cost_usd:.2f}). Synthesize from existing REPL variables."
                )
            self.subcalls_used += 1
            if recursive:
                self.recursive_calls += 1
            if depth > self.max_depth_reached:
                self.max_depth_reached = depth
            return None

    def record(self, rec: RlmSubcallRecord) -> None:
        with self._lock:
            self.total_usage = self.total_usage + rec.usage
            self.records.append(rec)

    def snapshot(self) -> tuple[int, int, int, Usage, list[RlmSubcallRecord]]:
        with self._lock:
            return (
                self.subcalls_used,
                self.recursive_calls,
                self.max_depth_reached,
                self.total_usage,
                list(self.records),
            )


@dataclass
class RlmMetrics:
    """Per-run RLM execution metrics exposed for empirical A/B benchmarking and inspection."""

    session_id: str
    repl_cells: int = 0
    repl_errors: int = 0
    repl_elapsed_ms: float = 0.0
    offloaded_user_chars: int = 0
    offloaded_tool_chars: int = 0
    ptc_tool_calls: int = 0
    ptc_errors: int = 0
    subcalls: int = 0
    recursive_calls: int = 0
    max_depth_reached: int = 0
    subcall_usage: Usage = field(default_factory=Usage)
    subcall_elapsed_ms: float = 0.0
    subcall_records: list[RlmSubcallRecord] = field(default_factory=list[RlmSubcallRecord])


_METRICS_LOCK = threading.Lock()
_LAST_METRICS: dict[str, RlmMetrics] = {}


def last_metrics(session_id: str) -> RlmMetrics | None:
    """Return the most recent RlmMetrics snapshot recorded for `session_id`."""
    with _METRICS_LOCK:
        return _LAST_METRICS.get(session_id)


def clear_metrics(session_id: str) -> None:
    """Evict stored RlmMetrics for `session_id` when a session is forgotten."""
    with _METRICS_LOCK:
        _LAST_METRICS.pop(session_id, None)


def save_metrics(session_id: str, metrics: RlmMetrics) -> None:
    with _METRICS_LOCK:
        _LAST_METRICS[session_id] = metrics
