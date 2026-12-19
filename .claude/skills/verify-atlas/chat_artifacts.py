"""Doc and Canvas chat scenarios for `productivity-engine.py`: writing a Canvas, multi-version
Docs and Canvases, and applying batch `<review_comments>` in a follow-up turn."""

import json
import re
from typing import Any, Protocol, cast

import card_tour  # beside this file, on the script's path

from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.side_calls import is_side_call


class ChatFixture(Protocol):
    """What these scenarios use of the engine fixture."""

    model: FakeOpenAI


PIPELINE_CANVAS = """import {
  Bars, Metrics, Page, Section, Segmented, Table, useState,
} from "atlas/canvas";

const deals = [
  { account: "Acme", stage: "Proposal", amount: 120000 },
  { account: "Globex", stage: "Discovery", amount: 48000 },
];

export default function Pipeline() {
  const [shown, setShown] = useState<"All" | "Proposal">("All");
  const rows = deals.filter((d) => shown === "All" || d.stage === shown);
  return (
    <Page title="Q4 pipeline" summary="Where the open deals stand this quarter." width="wide">
      <Metrics metrics={[{ label: "Open pipeline", value: "$168,000" }]} />
      <Section heading="By account">
        <Segmented options={["All", "Proposal"]} value={shown} onChange={setShown} />
        <Bars
          bars={rows.map((d) => ({ label: d.account, value: d.amount, display: "$" + d.amount }))}
        />
        <Table columns={["Account", "Stage"]} rows={rows.map((d) => [d.account, d.stage])} />
      </Section>
    </Page>
  );
}
"""

LAUNCH_DOC_V1 = """# Launch plan

## Timeline

Beta launch is 14 March.

## Owners

Alex owns docs.
"""

LAUNCH_DOC_V2 = """# Launch plan

## Timeline

Beta launch is 21 March.

## Owners

Alex owns docs.

## Risks

Legal review is still pending.
"""

LAUNCH_DOC_V3 = """# Launch plan

## Timeline

GA launch is 28 March.

## Owners

Alex and Priya own docs.

## Risks

Legal review approved.
"""


def _last_turn_items(body: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    """The latest user message's text and the conversation items after it."""
    items = conversation(body)
    users = [i for i, item in enumerate(items) if item.get("role") == "user"]
    if not users:
        return "", items
    at = users[-1]
    content = items[at].get("content")
    text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    return text, items[at + 1 :]


def _turn_outputs_with(body: dict[str, Any], key: str) -> list[dict[str, Any]]:
    """Decoded JSON tool outputs after the latest user message that carry `key`."""
    _, after = _last_turn_items(body)
    found: list[dict[str, Any]] = []
    for item in after:
        if item.get("type") != "function_call_output":
            continue
        try:
            parsed: Any = json.loads(str(item.get("output", "")))
        except ValueError:
            continue
        if isinstance(parsed, dict) and key in parsed:
            found.append(cast(dict[str, Any], parsed))
    return found


def _review_attr(body: dict[str, Any], name: str) -> str:
    """Attribute `name` from the latest user message's `<review_comments>` block."""
    last_user, _ = _last_turn_items(body)
    matched = re.search(rf'{name}="([^"]+)"', last_user)
    return matched.group(1) if matched else ""


def _chat_canvas(fixture: ChatFixture, given: dict[str, Any]) -> dict[str, object]:
    """The next run whose conversation holds `asked` writes `PIPELINE_CANVAS`, a Canvas whose
    switch (All, Proposal) filters its table, and says a line: `{"asked": "Q4 pipeline"}`."""
    asked = str(given["asked"])

    def in_the_chat(body: dict[str, Any]) -> bool:
        return not is_side_call(body) and asked in json.dumps(body.get("input"))

    fixture.model.reply(
        card_tour.say("Drawing the pipeline."),
        ToolCall("WriteCanvas", {"contents": PIPELINE_CANVAS}),
        when=in_the_chat,
    )
    fixture.model.reply(card_tour.say("It's in the chat.", end_turn=True), when=in_the_chat)
    return {"draws": asked}


def _chat_doc_versions(fixture: ChatFixture, given: dict[str, Any]) -> dict[str, object]:
    """Turn 1 writes a Doc v1 and updates it to v2; turn 2 applies `<review_comments>` as v3:
    `{"asked": "Write my launch plan"}`."""
    asked = str(given["asked"])

    def in_chat(body: dict[str, Any]) -> bool:
        return not is_side_call(body) and asked in json.dumps(body.get("input"), ensure_ascii=False)

    def turn_1(body: dict[str, Any]) -> bool:
        return in_chat(body) and "<review_comments" not in _last_turn_items(body)[0]

    def turn_2(body: dict[str, Any]) -> bool:
        last_user, _ = _last_turn_items(body)
        return in_chat(body) and "<review_comments" in last_user and 'target="doc"' in last_user

    def write_v2(body: dict[str, Any]) -> dict[str, Any]:
        doc_id = str(_turn_outputs_with(body, "doc_id")[0]["doc_id"])
        return {"doc_id": doc_id, "version": 1, "body": LAUNCH_DOC_V2}

    def write_v3(body: dict[str, Any]) -> dict[str, Any]:
        doc_id = _review_attr(body, "doc_id")
        current = int(_review_attr(body, "current_version") or "2")
        return {"doc_id": doc_id, "version": current, "body": LAUNCH_DOC_V3}

    fixture.model.reply(
        card_tour.say("Drafting the launch plan."),
        ToolCall("WriteDoc", {"title": "Launch plan", "body": LAUNCH_DOC_V1}),
        when=lambda b: turn_1(b) and len(_turn_outputs_with(b, "doc_id")) == 0,
    )
    fixture.model.reply(
        ToolCall("WriteDoc", write_v2),
        when=lambda b: turn_1(b) and len(_turn_outputs_with(b, "doc_id")) == 1,
    )
    fixture.model.reply(
        card_tour.say("Launch plan is updated to v2.", end_turn=True),
        when=lambda b: turn_1(b) and len(_turn_outputs_with(b, "doc_id")) >= 2,
    )
    fixture.model.reply(
        ToolCall("WriteDoc", write_v3),
        when=lambda b: turn_2(b) and len(_turn_outputs_with(b, "doc_id")) == 0,
    )
    fixture.model.reply(
        card_tour.say("Applied all pinned comments in v3.", end_turn=True),
        when=lambda b: turn_2(b) and len(_turn_outputs_with(b, "doc_id")) >= 1,
    )
    return {"writes_doc": asked}


def _chat_canvas_versions(fixture: ChatFixture, given: dict[str, Any]) -> dict[str, object]:
    """Turn 1 writes `PIPELINE_CANVAS` v1 and edits it to v2; turn 2 applies `<review_comments>`
    as v3: `{"asked": "Draw my Q4 pipeline"}`."""
    asked = str(given["asked"])

    def in_chat(body: dict[str, Any]) -> bool:
        return not is_side_call(body) and asked in json.dumps(body.get("input"), ensure_ascii=False)

    def turn_1(body: dict[str, Any]) -> bool:
        return in_chat(body) and "<review_comments" not in _last_turn_items(body)[0]

    def turn_2(body: dict[str, Any]) -> bool:
        last_user, _ = _last_turn_items(body)
        return in_chat(body) and "<review_comments" in last_user and 'target="canvas"' in last_user

    def edit_v2(body: dict[str, Any]) -> dict[str, Any]:
        canvas_id = str(_turn_outputs_with(body, "canvas_id")[0]["canvas_id"])
        return {
            "canvas_id": canvas_id,
            "edits": [{"old_string": '"$168,000"', "new_string": '"$212,000"'}],
        }

    def edit_v3(body: dict[str, Any]) -> dict[str, Any]:
        return {
            "canvas_id": _review_attr(body, "canvas_id"),
            "edits": [{"old_string": '"$212,000"', "new_string": '"$245,000 (2 deals)"'}],
        }

    fixture.model.reply(
        card_tour.say("Drawing the pipeline."),
        ToolCall("WriteCanvas", {"contents": PIPELINE_CANVAS}),
        when=lambda b: turn_1(b) and len(_turn_outputs_with(b, "canvas_id")) == 0,
    )
    fixture.model.reply(
        ToolCall("EditCanvas", edit_v2),
        when=lambda b: turn_1(b) and len(_turn_outputs_with(b, "canvas_id")) == 1,
    )
    fixture.model.reply(
        card_tour.say("Updated Q4 pipeline to v2.", end_turn=True),
        when=lambda b: turn_1(b) and len(_turn_outputs_with(b, "canvas_id")) >= 2,
    )
    fixture.model.reply(
        ToolCall("EditCanvas", edit_v3),
        when=lambda b: turn_2(b) and len(_turn_outputs_with(b, "canvas_id")) == 0,
    )
    fixture.model.reply(
        card_tour.say("Applied all Canvas comments in v3.", end_turn=True),
        when=lambda b: turn_2(b) and len(_turn_outputs_with(b, "canvas_id")) >= 1,
    )
    return {"draws_versions": asked}


SCENARIOS = {
    # The next chat run that holds the words writes a Canvas with a switch that filters its table:
    # `{"asked": …}`.
    "chat-canvas": _chat_canvas,
    # Writes a Doc v1 then v2, and applies `<review_comments>` as v3: `{"asked": …}`.
    "chat-doc-versions": _chat_doc_versions,
    # Writes `PIPELINE_CANVAS` v1 then edits to v2, and applies `<review_comments>` as v3:
    # `{"asked": …}`.
    "chat-canvas-versions": _chat_canvas_versions,
}
