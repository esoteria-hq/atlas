"""Truncated source evidence preserves immutable ownership while message bodies remain temporary."""

import json
from dataclasses import replace

from atlas.store.observations import Admission, Observation, admission_of, context_of


def test_large_message_keeps_thread_and_campaign_references_without_an_unbounded_body() -> None:
    observation = Observation(
        "declared.changed",
        "account-one",
        "campaign.receipt:event-one",
        "reply-one",
        10,
        {
            "account_grants": "current-read-grants",
            "campaign_id": "campaign-one",
            "campaign_revision": 7,
            "message": {"thread_id": "thread-one", "text": "x" * 20000},
            "source_grants": ["current-selected-source"],
            "watch_id": "watch-one",
            "watch_revision": "revision-one",
            "device_scope_key": "current-device-scope",
        },
    )
    retained = context_of(observation)
    assert retained["context_truncated"] is True
    assert retained["campaign_id"] == "campaign-one"
    assert retained["campaign_revision"] == 7
    assert retained["message"] == {"thread_id": "thread-one"}
    assert retained["source_grants"] == ["current-selected-source"]
    assert retained["watch_id"] == "watch-one"
    assert retained["watch_revision"] == "revision-one"
    assert retained["device_scope_key"] == "current-device-scope"
    assert len(json.dumps(retained).encode()) < 16000


def test_truncated_observation_keeps_safe_absent_grant_and_thread_defaults() -> None:
    retained = context_of(
        Observation(
            "declared.changed",
            "account-one",
            "campaign.receipt:event-one",
            "reply-one",
            10,
            {"content": "x" * 20000, "campaign_id": "campaign-one", "campaign_revision": 1},
        )
    )
    assert retained["source_grants"] == []
    assert retained["message"] == {"thread_id": None}
    assert retained["campaign_revision"] == 1


def test_admission_reads_the_same_binding_and_grants_after_truncation() -> None:
    observation = Observation(
        "slack.thread",
        "account-one",
        "channel-one:1.0",
        "version-one",
        10,
        {
            "route": "route-one",
            "binding_revision": 3,
            "account_grants": "current-read-grants",
            "source_grants": [{"connection_id": "account-two", "grants": "other-grants"}],
            "content": "x" * 20000,
        },
    )
    expected = Admission(
        "route-one",
        3,
        "current-read-grants",
        [{"connection_id": "account-two", "grants": "other-grants"}],
    )
    assert admission_of(observation) == expected
    assert admission_of(replace(observation, context=context_of(observation))) == expected
    assert admission_of(replace(observation, context={})) == Admission(None, None, None, [])
