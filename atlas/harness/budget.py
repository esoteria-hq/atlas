"""One execution quantum: main model calls, then a no-tools closing call
(docs/adr/2026-10-14-long-tasks-are-guarded-as-hermes-guards-them.md).

Its wrap-up request rewords Hermes's `MAX_ITERATIONS_SUMMARY_REQUEST` (commit 517b5e1); see
THIRD_PARTY_NOTICES.md."""

from dataclasses import dataclass
from typing import Literal

# Retained operating quantum; see docs/adr/2026-10-11-task-checkpoints-preserve-authorized-work.md.
MAX_ITERATIONS = 90

GRACE_REQUEST = (
    "Write a private checkpoint for yourself, not a reply: the user won't see it, and you'll "
    "carry on this same task from it straight after. Don't call tools. Record what you need to "
    "carry on without redoing or losing anything:\n"
    "- the whole objective still open, with the user's later corrections and any restrictions;\n"
    "- what's done, with receipts or ids;\n"
    "- cards waiting on the user, by id, and anything whose outcome is uncertain;\n"
    "- files and results you made, by path;\n"
    "- what's left, any blocker, and your next step.\n"
    "Use actual dates. Leave out credentials, errors you've already got past and questions "
    "already settled. Card payloads and step outcomes are already in the task note, so refer to "
    "them by id. Don't record anything as done that the task note doesn't show as done."
)

CHECK_IN_REQUEST = (
    "You've worked on this a long time. Without calling tools, tell the user in plain words what "
    "you've found and done so far, what is left and the next step, and ask whether to keep going. "
    "Tool use pauses only for this progress check. Continue resumes the task with currently "
    "available tools and accounts. Describe a source or permission as unavailable only when "
    "earlier tool results establish it; this pause alone is not evidence of lost access."
)
SUBAGENT_LIMIT_REQUEST = (
    "You've reached your limit of model calls for this assignment. Without calling tools, report "
    "to the agent that assigned you what you've found and done so far, with its evidence, what is "
    "left and the next step."
)
SUBAGENT_LIMIT_NOTE = (
    "Stopped at its limit of {calls} model calls before finishing, so this report is partial. "
    "What it found and what is left:"
)

SEARCHED_REQUEST = (
    "You've made as many web searches as this work allows, so the searching is over. Without "
    "calling tools, give your answer from what you've already found: what you found, with its "
    "sources, what you couldn't confirm, and what is left."
)

CODE_LIMIT_REQUEST = (
    "You have reached the step budget for this run. Without calling tools, provide a concise "
    "final answer summarizing what you changed, what you verified, any remaining work or "
    "blockers, and concrete next steps."
)

CODE_WARNING_THRESHOLD = 10

type Closing = Literal["checkpoint", "check-in", "limit", "searched", "code_limit"]
CLOSING_REQUESTS: dict[Closing, str] = {
    "checkpoint": GRACE_REQUEST,
    "check-in": CHECK_IN_REQUEST,
    "limit": SUBAGENT_LIMIT_REQUEST,
    "searched": SEARCHED_REQUEST,
    "code_limit": CODE_LIMIT_REQUEST,
}


@dataclass
class Budget:
    """Counts a run's model calls. Once `max_iterations` are spent the run gets one grace call,
    without tools, asked to checkpoint remaining work."""

    max_iterations: int = MAX_ITERATIONS
    spent: int = 0

    def spend(self) -> None:
        self.spent += 1

    @property
    def remaining(self) -> int:
        """Model calls remaining before the closing grace call."""
        return max(0, self.max_iterations - self.spent)

    def code_warning(self) -> str | None:
        """Concise step-budget countdown notice once entering the final 10 steps."""
        left = self.remaining
        if 0 < left <= CODE_WARNING_THRESHOLD:
            return (
                f"Step budget: {self.spent} of {self.max_iterations} steps used "
                f"({left} remaining). Finish verification and prepare your final answer."
            )
        return None

    @property
    def grace(self) -> bool:
        """The next call is the grace call: every iteration has been spent."""
        return self.spent >= self.max_iterations
