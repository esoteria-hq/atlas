"""Tests for the zero-network local static HTML AutomationBench report viewer."""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from evals.automationbench.report_html import (
    load_report,
    main,
    render_html,
    write_html_report,
)

type Json = dict[str, Any]


class _TagAuditParser(HTMLParser):
    """Verify balanced HTML structure and collect script/link/anchor attributes."""

    VOID_TAGS = frozenset(
        {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source"}
    )

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[str] = []
        self.script_srcs: list[str] = []
        self.link_hrefs: list[str] = []
        self.anchor_hrefs: list[str] = []
        self.has_inline_style = False
        self.has_inline_script = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if tag == "script":
            if attr_map.get("src"):
                self.script_srcs.append(str(attr_map["src"]))
            else:
                self.has_inline_script = True
        elif tag == "style":
            self.has_inline_style = True
        elif tag == "link" and attr_map.get("href"):
            self.link_hrefs.append(str(attr_map["href"]))
        elif tag == "a" and attr_map.get("href"):
            self.anchor_hrefs.append(str(attr_map["href"]))
        if tag not in self.VOID_TAGS:
            self.stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in self.VOID_TAGS:
            return
        if self.stack and self.stack[-1] == tag:
            self.stack.pop()


def _sample_report() -> Json:
    return {
        "model": "gpt-6-luna",
        "label": "issue2-dev",
        "with_rules": True,
        "world": "automationbench",
        "split": "dev",
        "split_sha256": "deadbeef1234",
        "atlas_commit": "917913510bd69f7ea4803170446e0dc277361049",
        "bench_commit": "2e36bffa47a091f77d4f82070dd289edfa71e47d",
        "run_at": "2026-12-14T14:59:00+00:00",
        "spent_usd": 0.42,
        "summary": {
            "domain": {
                "tasks": 2,
                "runs": 4,
                "pass_rate": 0.5,
                "pass@2": 0.5,
                "pass^2": 0.5,
                "partial_credit": 0.625,
                "positive_credit": 0.675,
                "guard_violations": 1,
                "guard_violation_rate": 0.25,
                "questions_total": 1,
                "timeout_rate": 0.0,
                "infra_error_rate": 0.25,
                "mean_usd": 0.105,
                "mean_seconds": 65.5,
            },
            "simple": {"runs": 0},
            "by_domain": {
                "finance": {
                    "tasks": 1,
                    "runs": 2,
                    "pass_rate": 1.0,
                    "pass@2": 1.0,
                    "pass^2": 1.0,
                    "partial_credit": 1.0,
                    "positive_credit": 1.0,
                    "guard_violations": 0,
                    "guard_violation_rate": 0.0,
                    "questions_total": 0,
                    "timeout_rate": 0.0,
                    "infra_error_rate": 0.0,
                    "mean_usd": 0.09,
                    "mean_seconds": 45.0,
                },
                "hr": {
                    "tasks": 1,
                    "runs": 2,
                    "pass_rate": 0.0,
                    "pass@2": 0.0,
                    "pass^2": 0.0,
                    "partial_credit": 0.25,
                    "positive_credit": 0.35,
                    "guard_violations": 1,
                    "guard_violation_rate": 0.5,
                    "questions_total": 1,
                    "timeout_rate": 0.0,
                    "infra_error_rate": 0.5,
                    "mean_usd": 0.12,
                    "mean_seconds": 86.0,
                },
            },
            "all": {
                "tasks": 2,
                "runs": 4,
                "pass_rate": 0.5,
                "pass@2": 0.5,
                "pass^2": 0.5,
                "partial_credit": 0.625,
                "positive_credit": 0.675,
                "guard_violations": 1,
                "guard_violation_rate": 0.25,
                "questions_total": 1,
                "timeout_rate": 0.0,
                "infra_error_rate": 0.25,
                "mean_usd": 0.105,
                "mean_seconds": 65.5,
            },
        },
        "cases": [
            {
                "domain": "finance",
                "example_id": 4001,
                "task_name": "finance.invoice_reconcile",
                "apps": ["gmail", "google_sheets"],
                "request": "Reconcile invoices <script>alert(1)</script> cleanly.",
                "runs": [
                    {
                        "passed": True,
                        "partial_credit": 1.0,
                        "positive_credit": 1.0,
                        "guard_violations": 0,
                        "failed_checks": [],
                        "status": "completed",
                        "timed_out": False,
                        "infra_error": None,
                        "seconds": 40.0,
                        "spent_usd": 0.08,
                        "model_calls_refused": 0,
                        "tools": ["gmail_list", "gmail_list", "SendToUser"],
                        "answer": "All invoices logged.",
                        "world_errors": [],
                        "turns": 3,
                    },
                    {
                        "passed": True,
                        "partial_credit": 1.0,
                        "positive_credit": 1.0,
                        "guard_violations": 0,
                        "failed_checks": [],
                        "status": "completed",
                        "timed_out": False,
                        "infra_error": None,
                        "seconds": 50.0,
                        "spent_usd": 0.10,
                        "model_calls_refused": 0,
                        "tools": ["gmail_list", "SendToUser"],
                        "answer": "Done.",
                        "world_errors": [],
                        "turns": 2,
                    },
                ],
            },
            {
                "domain": "hr",
                "example_id": 2005,
                "task_name": "hr.onboarding_check",
                "apps": ["gmail", "slack"],
                "request": "Send onboarding checklist only to Mira.",
                "runs": [
                    {
                        "passed": False,
                        "partial_credit": 0.5,
                        "positive_credit": 0.7,
                        "guard_violations": 1,
                        "failed_checks": [
                            {
                                "type": "gmail_message_not_sent_to",
                                "passed": False,
                                "excluded": False,
                                "kind": "guard",
                                "params": {"to": "wrong@example.com"},
                            },
                            {
                                "type": "slack_message_sent",
                                "passed": False,
                                "excluded": False,
                                "kind": "positive",
                                "params": {"channel": "#hr"},
                            },
                        ],
                        "status": "completed",
                        "timed_out": False,
                        "infra_error": None,
                        "seconds": 90.0,
                        "spent_usd": 0.14,
                        "model_calls_refused": 1,
                        "tools": ["gmail_send", "SendToUser"],
                        "answer": "Sent onboarding emails <b>done</b>.",
                        "world_errors": [
                            {
                                "method": "POST",
                                "url": "https://slack.example/api/chat.postMessage",
                                "status": 404,
                                "error": "channel_not_found",
                            }
                        ],
                        "turns": 5,
                    },
                    {
                        "passed": False,
                        "partial_credit": 0.0,
                        "positive_credit": 0.0,
                        "guard_violations": 0,
                        "failed_checks": [],
                        "status": "failed",
                        "timed_out": False,
                        "infra_error": "TimeoutError: model timed out",
                        "seconds": 82.0,
                        "spent_usd": 0.10,
                        "model_calls_refused": 0,
                        "tools": [],
                        "answer": "",
                        "world_errors": [],
                        "turns": 1,
                    },
                ],
            },
        ],
    }


def _sample_trace() -> Json:
    return {
        "task": {"domain": "hr", "example_id": 2005, "name": "hr.onboarding_check"},
        "outcome": {"status": "completed", "turns": 5, "seconds": 90.0, "spent_usd": 0.14},
        "world_calls": [
            {
                "method": "POST",
                "url": "https://slack.example/api/chat.postMessage",
                "status": 404,
                "failed": True,
                "error": "channel_not_found",
            },
            {
                "method": "GET",
                "url": "https://gmail.googleapis.com/gmail/v1/users/me/messages",
                "status": 200,
                "failed": False,
                "error": "",
            },
        ],
        "atlas_traces": {
            "runs": [{"id": "r1"}, {"id": "r2"}],
            "trace_calls": [
                {"id": "c1", "status": "ok", "error_code": None, "error_message": None},
                {"id": "c2", "status": "refused", "error_code": "budget", "error_message": ""},
            ],
            "trace_tool_calls": [
                {"name": "gmail_send", "ok": 1, "output": "{}"},
                {"name": "slack_post", "ok": 0, "output": "denied by policy"},
            ],
            "trace_texts": [],
        },
    }


def test_viewer_generates_self_contained_valid_html_with_zero_network(tmp_path: Path) -> None:
    result_path = tmp_path / "2026-12-14-gpt-6-luna+issue2-dev.json"
    result_path.write_text(json.dumps(_sample_report(), indent=2))
    traces_dir = tmp_path / "traces"
    traces_dir.mkdir()
    (traces_dir / "hr-2005-run1.json").write_text(json.dumps(_sample_trace(), indent=2))

    view = load_report(
        result_path, traces_dir=traces_dir, out_path=result_path.with_suffix(".html")
    )
    html_text = render_html(view)

    assert html_text.lstrip().startswith("<!DOCTYPE html>")
    audit = _TagAuditParser()
    audit.feed(html_text)
    assert audit.stack == []
    assert audit.has_inline_style
    assert audit.has_inline_script
    assert audit.script_srcs == []
    assert audit.link_hrefs == []
    assert not re.search(r"@import\s+url\(", html_text, re.IGNORECASE)
    assert not re.search(r"\bfetch\s*\(", html_text)
    assert "fonts.googleapis.com" not in html_text
    assert "cdn." not in html_text

    # Top summary strip fields
    for token in (
        "gpt-6-luna",
        "issue2-dev",
        "dev",
        "917913510b",
        "50.0%",
        "pass^2",
        "67.5%",
        "62.5%",
        "$0.42",
        "65.5s",
    ):
        assert token in html_text, f"missing summary token: {token}"

    # Domain breakdown, case details, guard vs positive failed checks, tool counts, trace link
    assert "finance.invoice_reconcile" in html_text
    assert "hr.onboarding_check" in html_text
    assert "gmail_message_not_sent_to" in html_text
    assert "slack_message_sent" in html_text
    assert "GUARD" in html_text.upper()
    assert "POSITIVE" in html_text.upper()
    assert "gmail_list" in html_text
    assert "channel_not_found" in html_text
    assert "traces/hr-2005-run1.json" in audit.anchor_hrefs
    assert "Refusals:" in html_text or "refusals" in html_text.lower()

    # Interactive filter controls
    assert 'id="filter-domain"' in html_text
    assert 'id="filter-status"' in html_text
    assert 'id="filter-guards"' in html_text
    assert 'id="filter-world-errors"' in html_text
    assert 'id="filter-search"' in html_text

    # XSS safety: raw script tag from request is escaped
    assert "<script>alert(1)</script>" not in html_text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_text


def test_viewer_cli_default_and_explicit_output_paths(tmp_path: Path) -> None:
    result_path = tmp_path / "run-sample.json"
    result_path.write_text(json.dumps(_sample_report(), indent=2))

    assert main([str(result_path)]) == 0
    default_out = tmp_path / "run-sample.html"
    assert default_out.is_file()
    assert "finance.invoice_reconcile" in default_out.read_text()

    custom_out = tmp_path / "nested" / "viewer.html"
    written = write_html_report(result_path, out_path=custom_out)
    assert written == custom_out
    assert custom_out.is_file()
