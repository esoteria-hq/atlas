"""Tests for AutomationBench's Gmail adapter timestamp normalization."""

import json
from typing import Any

import httpx

from evals.automationbench.gmail import Gmail

type Json = dict[str, Any]

USER = "agent@company.example.com"


def test_epoch_seconds_timestamps_normalize_to_milliseconds_and_real_date() -> None:
    gmail = Gmail(USER)
    url = (
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/msg_renewal_policy_vp?format=full"
    )
    raw: Json = {
        "id": "msg_renewal_policy_vp",
        "thread_id": "thr_renewal",
        "from": "vp@company.example.com",
        "to": [USER],
        "subject": "Renewal Policy",
        "body_plain": "See updated renewal terms.",
        "label_ids": ["INBOX"],
        "date": 1771056000,
        "internal_date": 1771056000,
    }

    message = gmail.response(httpx.Request("GET", url), json.dumps(raw)).json()
    headers = {h["name"]: h["value"] for h in message["payload"]["headers"]}

    assert message["internalDate"] == "1771056000000"
    assert headers["Date"] == "Sat, 14 Feb 2026 08:00:00 +0000"


def test_epoch_millisecond_timestamps_remain_unchanged() -> None:
    gmail = Gmail(USER)
    url = "https://gmail.googleapis.com/gmail/v1/users/me/messages/msg_ms?format=full"
    raw: Json = {
        "id": "msg_ms",
        "thread_id": "thr_ms",
        "from": "vp@company.example.com",
        "to": [USER],
        "subject": "Already ms",
        "body_plain": "Body",
        "label_ids": ["INBOX"],
        "internal_date": 1771578000000,
    }

    message = gmail.response(httpx.Request("GET", url), json.dumps(raw)).json()
    headers = {h["name"]: h["value"] for h in message["payload"]["headers"]}

    assert message["internalDate"] == "1771578000000"
    assert headers["Date"] == "Fri, 20 Feb 2026 09:00:00 +0000"
