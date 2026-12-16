import json

from atlas.harness.loop_policy import (
    LoopPolicyConfig,
    LoopPolicyTracker,
    LoopVerdict,
    canonical_hash,
)


def test_canonical_hash_normalizes_json_key_order() -> None:
    first = canonical_hash('{"b": 2, "a": 1}')
    second = canonical_hash({"a": 1, "b": 2})
    assert first == second


def test_tier1_identical_repeat_nudges_at_two_and_stops_when_ignored() -> None:
    tracker = LoopPolicyTracker()

    v1 = tracker.record_tool_call("Shell", {"cmd": "false"}, {"error": "exit 1"}, ok=False)
    v2 = tracker.record_tool_call("Shell", '{"cmd":"false"}', {"error": "exit 1"}, ok=False)
    v3 = tracker.record_tool_call("Shell", {"cmd": "false"}, {"error": "exit 1"}, ok=False)

    assert v1 == LoopVerdict(tier="none", action="continue", count=0, reminder=None)
    assert v2.tier == "identical_repeat"
    assert v2.action == "nudge"
    assert v2.count == 2
    assert v2.reminder is not None and "Shell" in v2.reminder
    assert v3.tier == "identical_repeat"
    assert v3.action == "stop"
    assert v3.count == 3
    assert v3.reminder is not None and "Stopped Shell" in v3.reminder


def test_tier2_tolerant_repeat_allows_three_retries_nudges_at_four_and_stops_at_five() -> None:
    tracker = LoopPolicyTracker()
    args = {"query": "acme status"}
    out: dict[str, list[str]] = {"hits": []}

    verdicts = [
        tracker.record_tool_call("WebSearch", args, out, ok=True, made_progress=False)
        for _ in range(5)
    ]

    assert [v.action for v in verdicts[:3]] == ["continue", "continue", "continue"]
    assert verdicts[3].tier == "tolerant_repeat"
    assert verdicts[3].action == "nudge"
    assert verdicts[3].count == 4
    assert verdicts[3].reminder is not None
    assert verdicts[4].tier == "tolerant_repeat"
    assert verdicts[4].action == "stop"
    assert verdicts[4].count == 5


def test_tier2_configured_tolerant_tool_allows_four_identical_calls() -> None:
    tracker = LoopPolicyTracker(LoopPolicyConfig(tolerant_tools=frozenset({"CustomPoll"})))

    v1 = tracker.record_tool_call("CustomPoll", {"id": "1"}, "pending")
    v2 = tracker.record_tool_call("CustomPoll", {"id": "1"}, "pending")
    v3 = tracker.record_tool_call("CustomPoll", {"id": "1"}, "pending")
    v4 = tracker.record_tool_call("CustomPoll", {"id": "1"}, "pending")

    assert [v.action for v in (v1, v2, v3)] == ["continue", "continue", "continue"]
    assert v4.tier == "tolerant_repeat"
    assert v4.action == "nudge"
    assert v4.count == 4


def test_tier3_changing_result_nudges_at_six_and_stops_at_seven() -> None:
    tracker = LoopPolicyTracker()
    args = {"url": "https://api.example/events"}

    verdicts = [
        tracker.record_tool_call("WebFetch", args, {"cursor": f"c{idx}"}, ok=True)
        for idx in range(1, 8)
    ]

    assert [v.action for v in verdicts[:5]] == ["continue"] * 5
    assert verdicts[5].tier == "changing_result"
    assert verdicts[5].action == "nudge"
    assert verdicts[5].count == 6
    assert verdicts[5].reminder is not None and "changing output" in verdicts[5].reminder
    assert verdicts[6].tier == "changing_result"
    assert verdicts[6].action == "stop"
    assert verdicts[6].count == 7


def test_tier3_before_tool_call_blocks_seventh_call_with_same_args() -> None:
    tracker = LoopPolicyTracker()
    args = json.dumps({"url": "https://api.example/page", "page": 1})
    for idx in range(6):
        tracker.record_tool_call("WebFetch", args, {"items": [idx]})

    blocked = tracker.before_tool_call("WebFetch", {"page": 1, "url": "https://api.example/page"})
    other = tracker.before_tool_call("WebFetch", {"page": 2, "url": "https://api.example/page"})

    assert blocked.tier == "changing_result"
    assert blocked.action == "stop"
    assert blocked.count == 7
    assert other.action == "continue"


def test_tier4_progress_cap_nudges_at_twenty_and_stops_at_twenty_one() -> None:
    tracker = LoopPolicyTracker()

    verdicts = [
        tracker.record_tool_call("Read", {"path": f"file_{idx}.md"}, f"body-{idx}", ok=True)
        for idx in range(1, 22)
    ]

    assert [v.action for v in verdicts[:19]] == ["continue"] * 19
    assert verdicts[19].tier == "progress_cap"
    assert verdicts[19].action == "nudge"
    assert verdicts[19].count == 20
    assert verdicts[19].reminder is not None and "wrap up" in verdicts[19].reminder.lower()
    assert verdicts[20].tier == "progress_cap"
    assert verdicts[20].action == "stop"
    assert verdicts[20].count == 21


def test_tier4_meaningful_progress_resets_counter_and_before_call_allows_progress_or_send() -> None:
    tracker = LoopPolicyTracker()
    for idx in range(20):
        tracker.record_tool_call("Read", {"path": f"doc_{idx}.md"}, f"text-{idx}")

    blocked_read = tracker.before_tool_call("Read", {"path": "doc_21.md"}, made_progress=False)
    allowed_write = tracker.before_tool_call(
        "WriteFile", {"path": "out.md", "content": "done"}, made_progress=True
    )
    allowed_send = tracker.before_tool_call("SendToUser", {"content": "Summary ready."})

    assert blocked_read.tier == "progress_cap"
    assert blocked_read.action == "stop"
    assert allowed_write.action == "continue"
    assert allowed_send.action == "continue"

    reset = tracker.record_tool_call(
        "WriteFile",
        {"path": "out.md", "content": "done"},
        {"ok": True},
        ok=True,
        made_progress=True,
    )
    assert reset.action == "continue"
    assert tracker.no_progress_steps == 0


def test_tier5_message_flood_stops_at_eight_consecutive_messages() -> None:
    tracker = LoopPolicyTracker()

    verdicts = [
        tracker.record_tool_call("SendToUser", {"content": f"ping {idx}"}, {"sent": True})
        for idx in range(1, 9)
    ]

    assert [v.action for v in verdicts[:7]] == ["continue"] * 7
    assert [v.count for v in verdicts[:7]] == [1, 2, 3, 4, 5, 6, 7]
    assert verdicts[7].tier == "message_flood"
    assert verdicts[7].action == "stop"
    assert verdicts[7].count == 8
    assert verdicts[7].reminder is not None and "message flood" in verdicts[7].reminder.lower()


def test_tier5_before_tool_call_blocks_eighth_send_to_user() -> None:
    tracker = LoopPolicyTracker()
    for idx in range(7):
        tracker.record_tool_call("SendToUser", {"content": f"update {idx}"}, {"sent": True})

    blocked = tracker.before_tool_call("SendToUser", {"content": "update 8"})

    assert blocked.tier == "message_flood"
    assert blocked.action == "stop"
    assert blocked.count == 8


def test_tier5_assistant_messages_and_resets_on_user_turn_or_distinct_tool_progress() -> None:
    tracker = LoopPolicyTracker()
    for _ in range(7):
        assert tracker.record_message(kind="assistant").action == "continue"

    # A failing tool does not break the flood streak.
    tracker.record_tool_call("Shell", {"cmd": "bad"}, "err", ok=False)
    assert tracker.message_streak == 7

    # Distinct successful tool activity resets the message streak.
    tracker.record_tool_call("Read", {"path": "notes.md"}, "fresh contents", ok=True)
    assert tracker.message_streak == 0

    for _ in range(7):
        tracker.record_message(kind="send_to_user")
    assert tracker.message_streak == 7

    tracker.record_user_turn()
    assert tracker.message_streak == 0
    assert tracker.record_message(kind="send_to_user").count == 1


def test_custom_config_limits_apply() -> None:
    tracker = LoopPolicyTracker(
        LoopPolicyConfig(
            identical_repeat_limit=3,
            tolerant_repeat_limit=2,
            changing_result_limit=3,
            progress_cap_limit=4,
            message_flood_limit=3,
            tolerant_tools=frozenset({"Poll"}),
        )
    )
    assert tracker.record_tool_call("Poll", {"id": 1}, "same").action == "continue"
    verdict = tracker.record_tool_call("Poll", {"id": 1}, "same")
    assert verdict.tier == "tolerant_repeat"
    assert verdict.action == "nudge"
    assert verdict.count == 2
