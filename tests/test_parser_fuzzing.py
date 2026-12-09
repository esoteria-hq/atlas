"""Property and fuzz tests for untrusted-input parsers across mail, documents, MCP, and webhooks."""

from __future__ import annotations

import io
import zipfile
from contextlib import suppress
from typing import Any, cast

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from atlas.api.contracts.rpc import RpcRequest
from atlas.api.contracts.webhooks import WebhookDelivery
from atlas.config import FileReadingSettings
from atlas.integrations import (
    custom_mcp,
    email_file_text,
    email_format,
    file_parse,
    file_text,
    mail_authentication,
    mail_quoted,
    mail_text,
    mcp,
    notebook_privacy,
    notebook_text,
    office_outline,
    plain_formats,
    slack_text,
    twilio_messaging,
    whatsapp_events,
)
from atlas.integrations.errors import ProviderError
from atlas.integrations.file_parse import ResourceLimitError
from atlas.integrations.mail_types import MailMessage
from atlas.slack_event_signing import valid as valid_slack_signature
from atlas.store import card_recipients
from atlas.tools import arguments, tool_outcome

_FUZZ = settings(max_examples=40, deadline=None)

_JSON_SCALARS = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(-10_000, 10_000),
    st.floats(allow_nan=False, allow_infinity=False),
    st.text(max_size=40),
)
_JSON_VALUES: st.SearchStrategy[object] = st.recursive(
    _JSON_SCALARS,
    lambda children: st.one_of(
        st.lists(children, max_size=5),
        st.dictionaries(st.text(max_size=20), children, max_size=5),
    ),
    max_leaves=15,
)
_SAFE_TAG_TOKEN = st.text(
    alphabet=st.characters(min_codepoint=33, max_codepoint=126, exclude_characters="<>\"'&\\"),
    min_size=4,
    max_size=20,
)


def _message(text: str = "", html: str = "") -> MailMessage:
    return MailMessage(
        message_id="m-1",
        sender="Sender <sender@example.com>",
        to="To <to@example.com>",
        cc="",
        date="2026-01-01T00:00:00Z",
        subject="Subject",
        text=text,
        attachments=[],
        html=html,
    )


@_FUZZ
@given(html=st.text(max_size=400), secret=_SAFE_TAG_TOKEN)
def test_html_to_text_never_crashes_or_leaks_hidden_tags(html: str, secret: str) -> None:
    wrapped = (
        f"<script>{secret}</script><style>{secret}</style>"
        f"<head><title>{secret}</title></head>{html}"
    )
    out = mail_text.html_to_text(wrapped)
    assert "\n\n\n" not in out
    assert out == out.strip()
    if secret not in html:
        assert secret not in out


@_FUZZ
@given(html=st.text(max_size=300))
def test_shown_inside_returns_normalized_cids(html: str) -> None:
    cids = mail_text.shown_inside(html)
    for cid in cids:
        assert cid == cid.strip().lower()
        assert not any(ch.isspace() for ch in cid)


@_FUZZ
@given(text=st.text(max_size=400), html=st.text(max_size=400), chars=st.integers(0, 120))
def test_mail_quoted_bounds_and_invariants(text: str, html: str, chars: int) -> None:
    cut_text, was_cut_text = mail_quoted.new_text(text)
    assert len(cut_text) <= len(text)
    if was_cut_text:
        assert cut_text

    cut_html, was_cut_html = mail_quoted.new_html(html)
    assert len(cut_html) <= len(html)
    if was_cut_html:
        assert cut_html

    shown = mail_quoted.preview(_message(text=text, html=html), chars)
    assert len(shown) <= chars
    assert "\n" not in shown and "\r" not in shown

    own = mail_quoted.own_words(_message(text=text, html=""))
    for line in own.splitlines():
        assert not line.lstrip().startswith(">")


@_FUZZ
@given(results=st.text(max_size=300), sender=st.text(max_size=80), own=st.text(max_size=80))
def test_mail_authentication_fail_closed_invariants(results: str, sender: str, own: str) -> None:
    out = mail_authentication.verdict(results, sender, own=own)
    assert out in {"passed", "failed", "unchecked", "own"}
    assert mail_authentication.passes(results, sender, own=own) == (out in {"passed", "own"})

    failed = mail_authentication.verdict(f"{results}; dmarc=fail", sender, own=own)
    if out != "own":
        assert failed == "failed"


@_FUZZ
@given(body=st.text(max_size=250), footer=st.text(max_size=120))
def test_email_format_escapes_script_and_javascript_hrefs(body: str, footer: str) -> None:
    poisoned = f"{body}\n<script>alert(1)</script>\njavascript:alert(2)"
    rendered = email_format.to_html(poisoned, footer=footer)
    assert "<script>" not in rendered.lower()
    assert 'href="javascript:' not in rendered.lower()


@_FUZZ
@given(words=st.text(max_size=250), markup=st.text(max_size=250))
def test_slack_text_roundtrip_and_unquoted(words: str, markup: str) -> None:
    assert slack_text.same_words(words, words)
    assert slack_text.same_words(words, markup) == slack_text.same_words(markup, words)
    written = slack_text.written(words, markup, {}, {})
    assert isinstance(written, str)
    cleaned = slack_text.unquoted(words)
    for line in cleaned.splitlines():
        assert not line.lstrip().startswith(">")


@_FUZZ
@given(raw=st.binary(max_size=600))
def test_plain_formats_and_eml_never_crash_or_emit_surrogates(raw: bytes) -> None:
    rtf = plain_formats.rtf_text(raw)
    rtf.encode("utf-8")
    plain_formats.calendar_text(raw).encode("utf-8")
    plain_formats.contacts_text(raw).encode("utf-8")
    email_file_text.eml_text(raw).encode("utf-8")


def test_rtf_lone_surrogate_is_dropped() -> None:
    text = plain_formats.rtf_text(b"{\\rtf1 hi\\u-10240 ?there}")
    text.encode("utf-8")
    assert "hi" in text and "there" in text


@_FUZZ
@given(raw=st.binary(max_size=500))
def test_document_parsers_fail_closed_on_arbitrary_bytes(raw: bytes) -> None:
    limits = FileReadingSettings(
        input_mb=0.06,
        expanded_mb=0.12,
        member_mb=0.06,
        package_entries=32,
    )
    assert office_outline.outline(raw, limits) is None or isinstance(
        office_outline.outline(raw, limits), office_outline.Outline
    )
    with suppress(zipfile.BadZipFile, ResourceLimitError, ValueError):
        file_parse.validate_package(raw, limits)

    with suppress(ValueError):
        notebook_text.notebook_text(raw)

    copied = notebook_privacy.reading_copy(raw)
    assert isinstance(copied, bytes)
    assert isinstance(file_text.plain_text(raw), bool)


def test_validate_package_rejects_oversized_zip_without_expanding() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("big.xml", b"a" * 50_000)
    limits = FileReadingSettings(expanded_mb=0.001, member_mb=0.001, package_entries=10)
    with pytest.raises(ResourceLimitError):
        file_parse.validate_package(buf.getvalue(), limits)


@_FUZZ
@given(value=_JSON_VALUES)
def test_mcp_tool_parsing_and_answer_invariants(value: object) -> None:
    valid = mcp.valid_definition(value)
    parsed = mcp.parse_tool(value)
    if valid:
        assert parsed is not None
        assert parsed.app == "" or (parsed.app.startswith("ui://") and len(parsed.app) <= 2048)
    if isinstance(value, dict):
        raw_dict = cast(dict[object, object], value)
        result_dict: dict[str, Any] = {str(k): v for k, v in raw_dict.items()}
        assert isinstance(mcp.valid_tool_result(result_dict), bool)
        try:
            answer = mcp.tool_answer(result_dict, "test-server")
            assert isinstance(answer, dict)
        except ProviderError:
            assert result_dict.get("isError") is True


@_FUZZ
@given(url=st.text(max_size=200))
def test_custom_mcp_endpoint_only_raises_value_error(url: str) -> None:
    try:
        checked = custom_mcp.endpoint(url)
        assert checked.startswith(("http://", "https://"))
    except ValueError:
        pass


@_FUZZ
@given(
    raw=st.binary(max_size=400),
    stamp=st.text(max_size=40),
    sig=st.text(max_size=100),
    secret=st.text(max_size=40),
)
def test_webhook_parsers_and_signature_checks_fail_closed(
    raw: bytes, stamp: str, sig: str, secret: str
) -> None:
    assert isinstance(valid_slack_signature(raw, stamp, sig, secret, now=1_700_000_000.0), bool)
    assert isinstance(
        twilio_messaging.verify_signature(
            "https://example.com/hook", raw, {"x-twilio-signature": sig}, {"auth_token": secret}
        ),
        bool,
    )
    assert isinstance(
        whatsapp_events.verify_signature(raw, {"x-hub-signature-256": sig}, {"app_secret": secret}),
        bool,
    )
    with suppress(ValueError):
        twilio_messaging.events(raw)
    with suppress(ValueError):
        whatsapp_events.events(raw, {"waba": "w1", "phone": "p1"})
    with suppress(ValidationError):
        WebhookDelivery.model_validate_json(raw)


@_FUZZ
@given(raw=st.text(max_size=300), value=_JSON_VALUES)
def test_tool_arguments_and_outcomes_and_rpc_fail_closed(raw: str, value: object) -> None:
    parsed = tool_outcome.parse_arguments(raw)
    assert parsed is None or isinstance(parsed, dict)
    outcome = tool_outcome.outcome_of(raw)
    assert len(outcome.summary) <= 200

    args: dict[str, Any] = {"n": value}
    assert arguments.whole_number(args, "n", default=7) >= 0
    assert 1 <= arguments.count(args, "n", default=3, at_most=10) <= 10
    assert arguments.flag(args, "n") is (value is True)

    assert isinstance(card_recipients.one_address(raw), bool)
    for entry in card_recipients.entries([raw]):
        assert entry and entry.strip(" ,;") == entry

    with suppress(ValidationError):
        RpcRequest.model_validate_json(raw)


def test_regression_deep_json_and_unicode_digits() -> None:
    deep = "[" * 2000 + "]" * 2000
    assert tool_outcome.parse_arguments(deep) is None
    assert tool_outcome.outcome_of(deep).ok is True
    with pytest.raises(ValueError):
        whatsapp_events.events(deep.encode("ascii"), {"waba": "w1", "phone": "p1"})

    for tricky in ("²", "١", "--5", " -5", True, False):
        assert arguments.whole_number({"n": tricky}, "n", default=9) == 9
        assert arguments.count({"n": tricky}, "n", default=4, at_most=10) == 4
