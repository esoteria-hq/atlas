"""Write each card's outcome in the card outcome examples (tests/api/card_outcome_examples.json)
as the engine decides it now (`store.card_outcomes`, `api.outcome_views`). Run
`uv run python scripts/card_outcome_examples.py` after changing how an outcome is decided."""

import json
from pathlib import Path
from typing import Any

from atlas.api.contracts.approval_actions import SlackDestination, SlackMessage
from atlas.api.contracts.approval_bodies import (
    CardBody,
    EmailCardBody,
    MacAppCardBody,
    QuoteCardBody,
    SlackCardBody,
)
from atlas.api.contracts.approval_email import EmailDraft
from atlas.api.contracts.approval_quotes import SalesQuote
from atlas.api.contracts.approvals import ApprovalCard, CardRateLimited, MacAppUse
from atlas.api.outcome_views import outcome_view
from atlas.store.approvals import Card
from atlas.store.card_outcomes import Cancelled, Ending, Expired, SentYourself, card_outcome

EXAMPLES = Path(__file__).resolve().parent.parent / "tests" / "api" / "card_outcome_examples.json"


def render() -> str:
    """The examples file with every outcome as the engine decides it now, one example a line."""
    examples = json.loads(EXAMPLES.read_text())
    for example in examples:
        card = example["card"]
        card["outcome"] = outcome_of(card, example["kept"])
    lines = (json.dumps(example, sort_keys=True, ensure_ascii=False) for example in examples)
    return "[\n" + ",\n".join(lines) + "\n]\n"


def outcome_of(card: dict[str, Any], kept: dict[str, Any]) -> dict[str, Any]:
    """`card`'s outcome on the wire, from the card as stored (its kind, status and who decided it,
    with `kept`) and as viewed."""
    drafts = kept["drafts"]
    stored = Card(
        id="card-1",
        session_id="chat",
        tool_call_id="call-1",
        connection_id=None,
        account="",
        kind=card["kind"],
        payload={},
        proposed_payload=None,
        summary=card["summary"],
        status=card["status"],
        problem=card.get("problem"),
        result_id=None,
        result_link=None,
        outcome={"saving_to_drafts": True, "mailbox": drafts["mailbox"]} if drafts else None,
        created_at=1.0,
        decided_at=None,
        decided_by=card.get("decided_by"),
    )
    decided = card_outcome(stored, _ending(kept["ending"]))
    return outcome_view(_view(card), decided).model_dump(mode="json")


def _ending(ending: dict[str, Any] | None) -> Ending | None:
    if ending is None:
        return None
    if ending["kind"] == "sent_yourself":
        return SentYourself(ending["stage"])
    return Expired(ending["waited"]) if ending["kind"] == "expired" else Cancelled()


def _body(raw: dict[str, Any] | None) -> CardBody | None:
    if not raw:
        return None
    kind = raw["kind"]
    if kind == "email.send":
        return EmailCardBody.model_construct(
            kind="email.send", email=EmailDraft.model_construct(to=raw["email"]["to"])
        )
    if kind == "slack.send":
        return SlackCardBody.model_construct(
            kind="slack.send",
            slack=SlackMessage.model_construct(
                destination=SlackDestination.model_construct(
                    kind=raw["slack"]["destination"]["kind"]
                )
            ),
        )
    if kind == "mac_app.use":
        return MacAppCardBody.model_construct(
            kind="mac_app.use", mac_app=MacAppUse.model_construct(app=raw["mac_app"]["app"])
        )
    if kind == "sales.quote":
        quote = raw.get("quote")
        return QuoteCardBody.model_construct(
            kind="sales.quote", quote=SalesQuote.model_validate(quote) if quote else None
        )
    return None


def _view(card: dict[str, Any]) -> ApprovalCard:
    fields = {key: value for key, value in card.items() if key != "outcome"}
    body = fields.pop("body", None)
    limited = fields.pop("rate_limited", None)
    return ApprovalCard.model_construct(
        **{"problem": None, **fields},
        body=_body(body),
        rate_limited=CardRateLimited.model_validate(limited) if limited else None,
    )


if __name__ == "__main__":
    EXAMPLES.write_text(render())
