import json
from contextlib import closing

import pytest

from atlas.config import ExecutionPolicy
from atlas.harness.loop_guards import LoopGuard
from atlas.harness.loop_policy import (
    LoopPolicyConfig,
    LoopPolicyTracker,
    LoopVerdict,
    canonical_hash,
)
from atlas.store import sessions, tasks
from atlas.store.db import connect
from atlas.tools.run_counts import makes_progress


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


def test_get_dynamic_tools_is_exempt_from_progress_cap_but_still_catches_repeats() -> None:
    tracker = LoopPolicyTracker()

    for idx in range(25):
        verdict = tracker.record_tool_call(
            "GetDynamicTools", {"query": f"tool-{idx}"}, {"tools": [f"Tool{idx}"]}, ok=True
        )
        assert verdict.action == "continue"
    assert tracker.no_progress_steps == 0

    for idx in range(20):
        tracker.record_tool_call("Read", {"path": f"file_{idx}.md"}, f"body-{idx}", ok=True)
    assert tracker.no_progress_steps == 20
    assert (
        tracker.before_tool_call("GetDynamicTools", {"pattern": "WriteRoundNote"}).action
        == "continue"
    )
    after_lookup = tracker.record_tool_call(
        "GetDynamicTools", {"pattern": "WriteRoundNote"}, {"tools": ["WriteRoundNote"]}, ok=True
    )
    assert after_lookup.action == "continue"
    assert tracker.no_progress_steps == 20

    # Exact identical repeat on GetDynamicTools is still caught.
    fresh = LoopPolicyTracker()
    args = {"pattern": "gmail"}
    out = {"tools": ["SearchEmailThreads"]}
    assert fresh.record_tool_call("GetDynamicTools", args, out, ok=True).action == "continue"
    nudge = fresh.record_tool_call("GetDynamicTools", args, out, ok=True)
    stop = fresh.record_tool_call("GetDynamicTools", args, out, ok=True)
    assert (nudge.tier, nudge.action, nudge.count) == ("identical_repeat", "nudge", 2)
    assert (stop.tier, stop.action, stop.count) == ("identical_repeat", "stop", 3)

    changing = LoopPolicyTracker()
    verdicts = [
        changing.record_tool_call("GetDynamicTools", args, {"v": idx}, ok=True)
        for idx in range(1, 7)
    ]
    last = verdicts[-1]
    assert (last.tier, last.action, last.count) == ("changing_result", "nudge", 6)
    blocked = changing.before_tool_call("GetDynamicTools", args)
    assert (blocked.tier, blocked.action, blocked.count) == ("changing_result", "stop", 7)


def test_round_and_record_keeping_writes_count_as_progress() -> None:
    assert makes_progress("WriteRoundNote", {"note": "Went over Gmail."})
    assert makes_progress("StartWakeUp", {"open_item": "oi-1", "why": "Reply arrived."})
    for action in ("write", "close", "withdraw_card"):
        assert makes_progress("UpdateOpenItems", {"action": action}), action
    for action in ("read", "search_closed", "get", "search"):
        assert not makes_progress("UpdateOpenItems", {"action": action}), action
    for action in ("write", "edit", "undo", "forget", "log"):
        assert makes_progress("UpdateRolodex", {"action": action}), action


@pytest.mark.parametrize(
    "toolset", ["round", "rolodex_check", "rolodex_reading", "child", "tidy_up"]
)
def test_loop_guard_gives_read_heavy_toolsets_higher_progress_cap(toolset: str) -> None:
    with closing(connect()) as database:
        sessions.create_session(database, f"s-{toolset}", source="round", model="m", now=10.0)
        message_id = sessions.add_message(
            database, f"s-{toolset}", sessions.Message("user", "Run."), now=10.0
        )
        task = tasks.begin(
            database,
            session_id=f"s-{toolset}",
            message_id=message_id,
            instruction="Run.",
            trigger="round" if toolset == "round" else "job",
            toolset=toolset,
            owner="atlas",
            now=10.0,
        )
        guard = LoopGuard(database, task, ExecutionPolicy())

        assert guard.policy_tracker.config.progress_cap_limit == 40
        assert guard.policy_tracker.config.identical_repeat_limit == 2
        assert guard.policy_tracker.config.changing_result_limit == 6

        for idx in range(25):
            args = json.dumps({"path": f"doc_{idx}.md"})
            assert guard.before("Read", args) is None
            assert guard.after("Read", args, json.dumps({"content": f"v{idx}"}), ok=True) == ""

        # Even at the cap (40 reads), progress writes and GetDynamicTools stay allowed and reset.
        for idx in range(25, 40):
            args = json.dumps({"path": f"doc_{idx}.md"})
            assert guard.before("Read", args) is None
            guard.after("Read", args, json.dumps({"content": f"v{idx}"}), ok=True)

        assert guard.before("Read", json.dumps({"path": "doc_40.md"})) is not None
        assert guard.before("GetDynamicTools", json.dumps({"pattern": "Round"})) is None
        assert guard.before("WriteRoundNote", json.dumps({"note": "Done."})) is None
        assert guard.before("StartWakeUp", json.dumps({"open_item": "oi-1", "why": "Due"})) is None
        write_args = json.dumps({"action": "write", "block": "x"})
        assert guard.before("UpdateOpenItems", write_args) is None
        guard.after(
            "UpdateOpenItems",
            write_args,
            json.dumps({"version": 2}),
            ok=True,
        )
        assert guard.policy_tracker.no_progress_steps == 0


def test_loop_guard_keeps_default_progress_cap_for_chat_and_wake_up() -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "s-chat", source="chat", model="m", now=10.0)
        message_id = sessions.add_message(
            database, "s-chat", sessions.Message("user", "Hi."), now=10.0
        )
        chat_task = tasks.begin(
            database,
            session_id="s-chat",
            message_id=message_id,
            instruction="Hi.",
            trigger="chat",
            toolset="chat",
            owner="atlas",
            now=10.0,
        )
        chat_guard = LoopGuard(database, chat_task, ExecutionPolicy())
        bare_guard = LoopGuard(database, None, ExecutionPolicy())
        assert chat_guard.policy_tracker.config.progress_cap_limit == 20
        assert bare_guard.policy_tracker.config.progress_cap_limit == 20


def test_tier4_progress_cap_counts_parallel_turns_not_individual_calls() -> None:
    tracker = LoopPolicyTracker()

    for turn in range(1, 20):
        tracker.begin_turn()
        for call in range(5):
            args = {"path": f"t{turn}_c{call}.md"}
            assert tracker.before_tool_call("Read", args).action == "continue"
            verdict = tracker.record_tool_call("Read", args, f"body-{turn}-{call}", ok=True)
            assert verdict.action == "continue"
    assert tracker.no_progress_steps == 19

    tracker.begin_turn()
    first = tracker.record_tool_call("Read", {"path": "t20_c0.md"}, "body-20-0", ok=True)
    assert (first.tier, first.action, first.count) == ("progress_cap", "nudge", 20)
    for call in range(1, 5):
        args = {"path": f"t20_c{call}.md"}
        assert tracker.before_tool_call("Read", args).action == "continue"
        verdict = tracker.record_tool_call("Read", args, f"body-20-{call}", ok=True)
        assert verdict.action == "continue"
    assert tracker.no_progress_steps == 20

    tracker.begin_turn()
    blocked = tracker.before_tool_call("Read", {"path": "t21_c0.md"})
    assert (blocked.tier, blocked.action, blocked.count) == ("progress_cap", "stop", 21)
    assert (
        tracker.before_tool_call("WriteFile", {"path": "out.md"}, made_progress=True).action
        == "continue"
    )
    assert (
        tracker.record_tool_call(
            "WriteFile", {"path": "out.md"}, {"ok": True}, ok=True, made_progress=True
        ).action
        == "continue"
    )
    assert tracker.no_progress_steps == 0
    assert (
        tracker.record_tool_call("Read", {"path": "t21_after_write.md"}, "body", ok=True).action
        == "continue"
    )
    assert tracker.no_progress_steps == 0


def test_tier4_begin_turn_with_same_turn_id_coalesces_streamed_chunks() -> None:
    tracker = LoopPolicyTracker()

    tracker.begin_turn("msg-1")
    tracker.record_tool_call("Read", {"path": "a.md"}, "a", ok=True)
    tracker.begin_turn("msg-1")
    tracker.record_tool_call("Read", {"path": "b.md"}, "b", ok=True)
    assert tracker.no_progress_steps == 1

    tracker.begin_turn("msg-2")
    tracker.record_tool_call("Read", {"path": "c.md"}, "c", ok=True)
    assert tracker.no_progress_steps == 2


def test_tier4_parallel_turn_still_catches_identical_repeats_within_same_turn() -> None:
    tracker = LoopPolicyTracker()
    tracker.begin_turn()

    v1 = tracker.record_tool_call("Shell", {"cmd": "false"}, {"error": "exit 1"}, ok=False)
    v2 = tracker.record_tool_call("Shell", {"cmd": "false"}, {"error": "exit 1"}, ok=False)
    v3 = tracker.record_tool_call("Shell", {"cmd": "false"}, {"error": "exit 1"}, ok=False)

    assert v1.action == "continue"
    assert (v2.tier, v2.action, v2.count) == ("identical_repeat", "nudge", 2)
    assert (v3.tier, v3.action, v3.count) == ("identical_repeat", "stop", 3)
    assert tracker.no_progress_steps == 1
