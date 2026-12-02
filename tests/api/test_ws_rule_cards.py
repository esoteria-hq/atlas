""" "Add rule?" cards from chat (.scratch/approvals-auto-review/issues/06): when the user says a
lasting rule, Atlas's `ProposeRuleChange` shows a click-only card (`rule.change`) with the exact
sentence and its list; nothing is saved until the user presses it, and then the rule is in
Settings → Auto-review, saved from chat. The card is the whole ask, as Grok Bot's is: the turn ends
on it with nothing said of it, and the user's press (Add rule or Not now) wakes Atlas in the chat
to confirm in a line. Update and Remove name a rule the user already has; a spoken approve never
decides one, and only chat and Compose offer the tool. A list holds 20 rules at most: a full list
gets no card, and neither Settings nor a click adds a 21st."""

import json
from contextlib import closing

import pytest

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.store import approvals, auto_review_rules
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog
from atlas.tools.discovery import defined
from atlas.tools.toolsets import tools_in
from tests.api.action_decisions import woken_told
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

FOLLOW_UPS = "Send my follow-up emails without asking"
CLIENTS = "Always ask before anything goes to a client"
NOW = 1_791_558_000.0


def propose(
    fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json, said: str, *, carded: bool = True
) -> tuple[Json, Json]:
    """A chat run in which the user says `said` and the model calls ProposeRuleChange once: what the
    call gave the model, and the card it made (empty when it made none). A call that made one
    ends the turn there (`carded`); one that didn't carries it on to an answer in words."""
    rpc.settle_review_turns()
    fake_openai.reply(ToolCall("ProposeRuleChange", arguments, call_id="call-rule"))
    if not carded:
        fake_openai.reply("Here's where your rules stand.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, said)
    made = [e for e in events if e["type"] == "approval.request"]
    return _output(), card_of(made) if made else {}


def _output() -> Json:
    """What the ProposeRuleChange call gave back, as its step kept it: a call that made a card
    ended the turn, so no later request carries it to the model."""
    with closing(connect()) as database:
        (output,) = database.execute(
            "SELECT output FROM task_steps WHERE call_id = 'call-rule' ORDER BY rowid DESC LIMIT 1"
        ).fetchone()
    return json.loads(output)


def press(fake_openai: FakeOpenAI, rpc: Rpc, card: Json, decision: str) -> Json:
    """The user's click on the card, and its settled card; the wake it starts in the chat takes
    a one-line reply, sent through SendToUser as the wake asks."""
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Done, that's your rule now.", "end_turn": True})
    )
    decided = decide(rpc, card, decision)
    settled = updates_until_settled(rpc)[-1] if decision == "approve" else decided
    rpc.events_until_complete(session_id=card["session_id"])
    return settled


def kept_rule(text: str, kind: auto_review_rules.RuleKind) -> auto_review_rules.AutoReviewRule:
    with closing(connect()) as database:
        return auto_review_rules.add_rule(database, text, kind, "settings", now=NOW)


def test_a_lasting_rule_shows_an_add_rule_card_with_its_sentence_and_list(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    output, card = propose(
        fake_openai,
        rpc,
        {"action": "add", "sentence": FOLLOW_UPS, "list": "allow_automatically"},
        "From now on send my follow-ups without asking",
    )

    assert "approval_id" in output
    assert (card["kind"], card["status"], card["click_only"]) == ("rule.change", "pending", True)
    assert card["heading"] == "Add rule?"
    assert card["yes_word"] == "Add rule"
    assert card["rule"] == {
        "action": "add",
        "text": FOLLOW_UPS,
        "kind": "allow_automatically",
        "before": None,
    }
    # Nothing is saved until the click.
    assert rpc.call("auto_review.read")["allow_automatically"] == []


def test_pressing_the_card_saves_the_rule_from_chat_and_settings_shows_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, card = propose(
        fake_openai,
        rpc,
        {"action": "add", "sentence": FOLLOW_UPS, "list": "allow_automatically"},
        "From now on send my follow-ups without asking",
    )

    settled = press(fake_openai, rpc, card, "approve")

    assert settled["status"] == "sent"
    kept = rpc.call("auto_review.read")["allow_automatically"]
    assert [(rule["text"], rule["source"], rule["text_source"]) for rule in kept] == [
        (FOLLOW_UPS, "chat", "CHAT_REQUEST")
    ]


def test_the_card_is_the_whole_ask_so_the_turn_ends_on_it_with_nothing_said_of_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    rpc.settle_review_turns()
    asked = len(fake_openai.requests)
    output, card = propose(
        fake_openai,
        rpc,
        {"action": "add", "sentence": FOLLOW_UPS, "list": "allow_automatically"},
        "From now on send my follow-ups without asking",
    )

    # One model call, the one that made the card: no words follow it (Grok Bot's "send no
    # message describing the card"), and the model is told so.
    assert len(fake_openai.requests) == asked + 1
    history = rpc.call("session.history", {"session_id": card["session_id"]})["messages"]
    [said] = [m for m in history if m["role"] == "atlas"]
    assert said["text"] == ""
    assert [part["kind"] for part in said["parts"]] == ["approval"]
    assert "send no message describing it" in output["message"]


def test_pressing_add_rule_wakes_atlas_in_the_chat_to_confirm_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, card = propose(
        fake_openai,
        rpc,
        {"action": "add", "sentence": FOLLOW_UPS, "list": "allow_automatically"},
        "From now on send my follow-ups without asking",
    )

    press(fake_openai, rpc, card, "approve")

    told = woken_told(fake_openai.requests)
    assert "The user pressed Add rule on your rule card (Add rule to Allow automatically:" in told
    assert "It is saved in their Auto Review rules" in told
    assert "it needs a reply" in told
    history = rpc.call("session.history", {"session_id": card["session_id"]})["messages"]
    assert history[-1]["text"] == "Done, that's your rule now."


def test_not_now_saves_nothing_and_wakes_atlas_to_say_so(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    _, card = propose(
        fake_openai,
        rpc,
        {"action": "add", "sentence": CLIENTS, "list": "ask_first"},
        "Always ask before anything goes to a client",
    )
    assert card["no_word"] == "Not now"

    press(fake_openai, rpc, card, "dismiss")

    assert rpc.call("auto_review.read")["ask_first"] == []
    told = woken_told(fake_openai.requests)
    assert "The user pressed Not now on your rule card" in told
    assert "their rules stay as they were" in told


def test_a_rule_typed_in_settings_is_the_users_own_words(rpc: Rpc) -> None:
    [rule] = rpc.call("auto_review.add_rule", {"text": CLIENTS, "kind": "ask_first"})["ask_first"]

    assert (rule["source"], rule["text_source"]) == ("settings", "USER_TYPED")


def test_a_spoken_approve_never_decides_a_rule_card(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    _, card = propose(
        fake_openai,
        rpc,
        {"action": "add", "sentence": CLIENTS, "list": "ask_first"},
        "Always ask before anything goes to a client",
    )

    with pytest.raises(RpcError) as refused:
        rpc.call(
            "approval.decide",
            {"approval_id": card["id"], "decision": "approve", "by": "spoken"},
        )

    assert refused.value.code == RpcErrorCode.NEEDS_A_CLICK
    assert rpc.call("auto_review.read")["ask_first"] == []
    with closing(connect()) as database:
        stored = approvals.find_card(database, card["id"])
    assert stored is not None and stored.status == "pending"


def test_stopping_a_rule_offers_remove_for_it_and_the_click_removes_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    rule = kept_rule(FOLLOW_UPS, "allow_automatically")

    _, card = propose(
        fake_openai,
        rpc,
        {"action": "remove", "rule_id": rule.id},
        "Stop sending follow-ups on your own",
    )

    assert card["heading"] == "Remove rule?"
    assert card["yes_word"] == "Remove rule"
    assert card["rule"] == {
        "action": "remove",
        "text": FOLLOW_UPS,
        "kind": "allow_automatically",
        "before": None,
    }
    assert len(rpc.call("auto_review.read")["allow_automatically"]) == 1

    settled = press(fake_openai, rpc, card, "approve")
    assert settled["status"] == "sent"
    assert rpc.call("auto_review.read")["allow_automatically"] == []
    # The user sees the button they pressed gone through, the engine's yes word, never Saved.
    assert settled["outcome"]["word"] == "Removed rule"


def test_an_update_card_shows_the_rule_before_and_after_and_the_click_changes_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    rule = kept_rule(FOLLOW_UPS, "allow_automatically")
    changed = "Send my follow-up emails to existing customers without asking"

    _, card = propose(
        fake_openai,
        rpc,
        {
            "action": "update",
            "rule_id": rule.id,
            "sentence": changed,
            "list": "allow_automatically",
        },
        "Actually only for existing customers",
    )

    assert card["heading"] == "Update rule?"
    assert card["rule"] == {
        "action": "update",
        "text": changed,
        "kind": "allow_automatically",
        "before": {"text": FOLLOW_UPS, "kind": "allow_automatically"},
    }

    assert press(fake_openai, rpc, card, "approve")["status"] == "sent"
    kept = rpc.call("auto_review.read")["allow_automatically"]
    assert [(each["id"], each["text"]) for each in kept] == [(rule.id, changed)]


def test_an_edit_in_settings_into_another_rules_words_in_other_capitals_leaves_that_rule(
    rpc: Rpc,
) -> None:
    """Rules match whatever their capitals, as adding one does: an edit into the words of a rule
    the list holds leaves that rule, not a twin the user would remove twice. Sent again under
    its request key, the edit is answered the same."""
    kept = rpc.call("auto_review.add_rule", {"text": FOLLOW_UPS, "kind": "allow_automatically"})
    edited = kept_rule(CLIENTS, "allow_automatically")
    edit = {
        "rule_id": edited.id,
        "text": FOLLOW_UPS.upper(),
        "kind": "allow_automatically",
        "request_key": "edit-1",
    }

    answered = rpc.call("auto_review.edit_rule", edit)

    assert answered == kept
    assert rpc.call("auto_review.edit_rule", edit) == answered
    assert rpc.call("auto_review.read") == answered


def test_an_edit_into_a_full_lists_words_in_other_capitals_takes_no_room(rpc: Rpc) -> None:
    _fill("allow_automatically")
    full = rpc.call("auto_review.read")
    edited = kept_rule(CLIENTS, "ask_first")
    edit = {"rule_id": edited.id, "text": full["allow_automatically"][0]["text"].upper()}

    answered = rpc.call("auto_review.edit_rule", {**edit, "kind": "allow_automatically"})

    assert answered == full


def test_an_update_card_into_another_rules_words_in_other_capitals_leaves_that_rule(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    kept = kept_rule(FOLLOW_UPS, "allow_automatically")
    updated = kept_rule("Send my renewal emails without asking", "allow_automatically")

    _, card = propose(
        fake_openai,
        rpc,
        {
            "action": "update",
            "rule_id": updated.id,
            "sentence": FOLLOW_UPS.lower(),
            "list": "allow_automatically",
        },
        "Make that rule my follow-ups one",
    )
    settled = press(fake_openai, rpc, card, "approve")

    assert (settled["status"], settled["result_id"]) == ("sent", kept.id)
    rules = rpc.call("auto_review.read")["allow_automatically"]
    assert [(each["id"], each["text"]) for each in rules] == [(kept.id, FOLLOW_UPS)]


def test_a_rule_removed_before_the_click_fails_saying_so_and_changes_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    rule = kept_rule(FOLLOW_UPS, "allow_automatically")
    _, card = propose(
        fake_openai, rpc, {"action": "remove", "rule_id": rule.id}, "Stop the follow-up rule"
    )
    rpc.call("auto_review.remove_rule", {"rule_id": rule.id})

    settled = press(fake_openai, rpc, card, "approve")

    assert settled["status"] == "failed"
    assert settled["problem"] == "That rule is no longer in Settings, so nothing was changed."


def test_reading_the_rules_gives_their_ids_and_makes_no_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    rule = kept_rule(FOLLOW_UPS, "allow_automatically")

    output, card = propose(
        fake_openai, rpc, {"action": "read"}, "What rules do I have?", carded=False
    )

    assert card == {}
    assert output["allow_automatically"] == [{"rule_id": rule.id, "sentence": FOLLOW_UPS}]
    assert output["ask_first"] == []


def test_a_rule_naming_no_kept_rule_makes_no_card_and_lists_the_rules(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    rule = kept_rule(CLIENTS, "ask_first")

    output, card = propose(
        fake_openai,
        rpc,
        {"action": "remove", "rule_id": "not-a-rule"},
        "Stop that rule",
        carded=False,
    )

    assert card == {}
    assert "error" in output
    assert output["ask_first"] == [{"rule_id": rule.id, "sentence": CLIENTS}]


def test_a_rule_already_in_its_list_makes_no_card(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    kept_rule(FOLLOW_UPS, "allow_automatically")

    output, card = propose(
        fake_openai,
        rpc,
        {"action": "add", "sentence": f"  {FOLLOW_UPS} ", "list": "allow_automatically"},
        "From now on send my follow-ups without asking",
        carded=False,
    )

    assert card == {}
    assert "already" in output["message"]


def test_compose_offers_the_tool_up_front() -> None:
    assert "ProposeRuleChange" in tools_in("compose")
    assert "ProposeRuleChange" in defined("compose")


def test_a_chat_finds_the_tool_in_its_catalog_and_calls_it_through_call_dynamic_tool(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # A chat sends only Grok Bot's 21 always-sent tools; the rest are in its catalog.
    assert "ProposeRuleChange" in tools_in("chat")
    assert "ProposeRuleChange" not in defined("chat")
    rpc.settle_review_turns()
    rule = {"action": "add", "sentence": FOLLOW_UPS, "list": "allow_automatically"}
    called = {"namespace": "atlas", "toolName": "ProposeRuleChange", "arguments": rule}
    fake_openai.reply(ToolCall("CallDynamicTool", called, call_id="call-rule"))
    fake_openai.reply("It's on a card: press Add rule to keep it.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "From now on send my follow-ups without asking")

    with closing(connect()) as database:
        catalog = {tool["name"] for tool in frozen_tool_catalog(database, session_id)}
    sent = {tool["name"] for tool in fake_openai.requests[0]["tools"]}
    assert "ProposeRuleChange" in catalog and "ProposeRuleChange" not in sent
    card = card_of([e for e in events if e["type"] == "approval.request"])
    assert (card["kind"], card["rule"]["text"]) == ("rule.change", FOLLOW_UPS)


@pytest.mark.parametrize(
    "toolset", ["routine", "proactive", "wake_up", "round", "child", "first_discovery", "brief"]
)
def test_runs_atlas_starts_itself_never_offer_it(toolset: str) -> None:
    # A rule comes only from the user's own words.
    assert "ProposeRuleChange" not in tools_in(toolset)


def _fill(kind: auto_review_rules.RuleKind) -> None:
    for n in range(20):
        kept_rule(f"Email person{n}@acme.com without asking", kind)


def test_a_rule_for_a_full_list_makes_no_card_and_asks_which_to_remove(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _fill("allow_automatically")

    output, card = propose(
        fake_openai,
        rpc,
        {"action": "add", "sentence": FOLLOW_UPS, "list": "allow_automatically"},
        "From now on send my follow-ups without asking",
        carded=False,
    )

    assert card == {}
    assert output["error"] == (
        "No card was shown: the user already has 20 Allow automatically rules, the most there"
        " can be. Ask which one to remove or reword first."
    )
    assert len(output["allow_automatically"]) == 20


def test_a_list_filled_before_the_click_fails_saying_so_and_saves_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, card = propose(
        fake_openai,
        rpc,
        {"action": "add", "sentence": CLIENTS, "list": "ask_first"},
        "Always ask me before anything goes to a client",
    )
    _fill("ask_first")

    settled = press(fake_openai, rpc, card, "approve")

    assert settled["status"] == "failed"
    assert settled["problem"] == (
        "You already have 20 Ask first rules, the most there can be. Remove or reword one first."
    )
    assert CLIENTS not in [rule["text"] for rule in rpc.call("auto_review.read")["ask_first"]]


def test_settings_refuses_a_twenty_first_rule(rpc: Rpc) -> None:
    _fill("ask_first")

    with pytest.raises(RpcError) as refused:
        rpc.call("auto_review.add_rule", {"text": CLIENTS, "kind": "ask_first"})

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    assert len(rpc.call("auto_review.read")["ask_first"]) == 20
