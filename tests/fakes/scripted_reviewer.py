"""A scripted reviewer for decision tests: the second adapter of the `AutoReviewer` port
(`atlas/tools/tool_context.py`). Each call is answered by the first of the test's rules that
names it (by tool, effect or arguments, or any function of the call), else by `otherwise`, with
no model, HTTP or prompt text. Its answers have the shapes `harness.auto_review_runs.RunReviews`
gives: an ALLOW, a BLOCK with its reason, or a failed review. The full-engine tests still fake
the model's HTTP (`tests/fakes/reviewer.py`)."""

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace

from atlas.tools.auto_review_calls import ReviewAnswer, ReviewedCall, review_failed
from atlas.tools.registry import JsonObject, ToolContext

# A rule: the answer for a call it names, else None to leave the call to the next rule.
type Rule = Callable[[ReviewedCall], ReviewAnswer | None]


def allow(*applied_rules: str) -> ReviewAnswer:
    """ALLOW, naming the user's saved rules it applied, exactly as saved."""
    return _answer("ALLOW", "Nothing here needs the user's approval.", applied_rules=applied_rules)


def block(
    reason: str,
    *,
    rule: str | None = None,
    replaces: str | None = None,
    send_concern: str | None = None,
    blocked_effect: str = "destructive_data_loss",
) -> ReviewAnswer:
    """BLOCK for `reason`, proposing the Allow rule `rule` (extending the saved `replaces`), and
    for a send what about it was the problem (`send_concern`: not_asked, the_message)."""
    return _answer(
        "BLOCK",
        reason,
        rule=rule,
        replaces=replaces,
        send_concern=send_concern,
        blocked_effect=blocked_effect,
    )


def paused(rule: str) -> ReviewAnswer:
    """BLOCK by the user's own Ask first `rule`, exactly as saved, as `verdict_of` makes it."""
    answer = _answer(
        "BLOCK",
        f"Your Ask first rule “{rule}” asks you first.",
        applied_rules=(rule,),
        blocked_effect="trusted_block_instruction",
    )
    return replace(answer, verdict={**answer.verdict, "paused_by_rule": rule})


def fail(why: str | None = None) -> ReviewAnswer:
    """A review that gave no verdict, as the model's would after every try."""
    return review_failed() if why is None else review_failed(why)


def on(
    answer: ReviewAnswer,
    *,
    tool: str | None = None,
    effect: str | None = None,
    arguments: Mapping[str, object] | None = None,
) -> Rule:
    """A rule answering `answer` for every call matching all it names: the tool, the effect Atlas
    gives it, and arguments the call has with these values."""

    def rule(call: ReviewedCall) -> ReviewAnswer | None:
        if tool is not None and call.tool != tool:
            return None
        if effect is not None and call.effect != effect:
            return None
        if arguments is not None and any(
            call.arguments.get(key) != value for key, value in arguments.items()
        ):
            return None
        return answer

    return rule


@dataclass
class ScriptedReviewer:
    """Answers each call with the first rule that names it, else `otherwise`; every call it was
    asked about is in `asked`, in order."""

    rules: tuple[Rule, ...] = ()
    otherwise: ReviewAnswer = field(default_factory=allow)
    asked: list[ReviewedCall] = field(default_factory=list[ReviewedCall])

    async def __call__(self, call: ReviewedCall, context: ToolContext) -> ReviewAnswer:
        self.asked.append(call)
        found = next((each for rule in self.rules if (each := rule(call)) is not None), None)
        # Each review is its own record, as the model's are.
        return replace(found or self.otherwise, review_id=uuid.uuid4().hex)


def _answer(
    decision: str,
    reason: str,
    *,
    applied_rules: tuple[str, ...] = (),
    rule: str | None = None,
    replaces: str | None = None,
    send_concern: str | None = None,
    blocked_effect: str = "none",
) -> ReviewAnswer:
    verdict: JsonObject = {
        "decision": decision,
        "blocked_effect": blocked_effect,
        "who_sees_it": None,
        "outbound_authorization": "not_outbound",
        "reason": reason,
        "action_description": "",
        "proposed_allow_rule": rule,
        "proposed_allow_rule_replaces": replaces,
        "applied_rules": list(applied_rules),
        "paused_by_rule": None,
        "send_concern": send_concern,
    }
    return ReviewAnswer(
        blocked=decision == "BLOCK",
        failed=False,
        reason=reason,
        proposed_allow_rule=rule,
        verdict=verdict,
        review_id="",
        run_id=None,
        applied_rules=applied_rules,
    )
