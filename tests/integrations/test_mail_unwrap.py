"""Joining hard-wrapped plain-text email lines while preserving intentional structure."""

import httpx
import pytest

from atlas.integrations import gmail, outlook
from atlas.integrations.email_format import to_html, to_plain
from atlas.integrations.mail_quoted import new_text
from atlas.integrations.mail_unwrap import unwrap_hard_wrapped
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail
from tests.fakes.google_data import Mail


def test_returns_original_body_unchanged_when_no_joins_occur() -> None:
    original = "Hi Priya,\r\n\r\nBest,\r\nRowan"
    assert unwrap_hard_wrapped(original) == original
    assert unwrap_hard_wrapped("") == ""
    assert unwrap_hard_wrapped("Single line only.") == "Single line only."


def test_joins_mid_sentence_hard_wrapped_paragraph_and_sentence_boundary_at_margin() -> None:
    wrapped = (
        "Hi Priya,\n\n"
        "We finished reviewing the revised security questionnaire with our legal\n"
        "team this morning and signed off on the redlines. Can you confirm if\n"
        "Thursday at 2pm still works for the walkthrough?\n\n"
        "Thanks,\n"
        "Rowan"
    )
    unwrapped = unwrap_hard_wrapped(wrapped)

    assert unwrapped == (
        "Hi Priya,\n\n"
        "We finished reviewing the revised security questionnaire with our legal "
        "team this morning and signed off on the redlines. Can you confirm if "
        "Thursday at 2pm still works for the walkthrough?\n\n"
        "Thanks,\n"
        "Rowan"
    )
    assert unwrap_hard_wrapped(unwrapped) == unwrapped


def test_keeps_intentional_short_break_inside_wrapped_email() -> None:
    wrapped = (
        "We finished reviewing the revised security questionnaire with our legal\n"
        "team this morning and everything looks ready for signature.\n"
        "I am free Thursday.\n"
        "Let me know what time works."
    )
    unwrapped = unwrap_hard_wrapped(wrapped)

    assert unwrapped == (
        "We finished reviewing the revised security questionnaire with our legal "
        "team this morning and everything looks ready for signature.\n"
        "I am free Thursday.\n"
        "Let me know what time works."
    )


def test_consistent_paragraph_margin_joins_wrapped_sentences_with_capitalized_starts() -> None:
    wrapped = (
        "Our legal team reviewed every clause in the updated agreement today.\n"
        "Finance signed off on the annual pricing schedule for all forty seats\n"
        "Priya requested in October. Engineering also confirmed the timeline."
    )

    assert unwrap_hard_wrapped(wrapped) == (
        "Our legal team reviewed every clause in the updated agreement today. "
        "Finance signed off on the annual pricing schedule for all forty seats "
        "Priya requested in October. Engineering also confirmed the timeline."
    )
    assert unwrap_hard_wrapped(wrapped, consistent_margin=False) == wrapped


def test_narrow_consistent_margin_only_joins_lowercase_continuations() -> None:
    wrapped = (
        "Our security team reviewed the updated\n"
        "agreement with legal and confirmed we\n"
        "can proceed on Monday morning.\n"
        "Next steps follow below."
    )

    assert unwrap_hard_wrapped(wrapped) == (
        "Our security team reviewed the updated "
        "agreement with legal and confirmed we "
        "can proceed on Monday morning.\n"
        "Next steps follow below."
    )


def test_joins_indented_list_continuations_without_merging_siblings_or_trailing_prose() -> None:
    wrapped = (
        "- Send the updated security questionnaire and SOC 2 report to legal\n"
        "  before Friday afternoon so they can finish review.\n"
        "- Confirm Thursday at 2pm with Priya.\n"
        "1. First numbered item that wraps cleanly onto an indented line for\n"
        "   full clarity.\n"
        "Let me know if anything else is needed."
    )

    assert unwrap_hard_wrapped(wrapped) == (
        "- Send the updated security questionnaire and SOC 2 report to legal "
        "before Friday afternoon so they can finish review.\n"
        "- Confirm Thursday at 2pm with Priya.\n"
        "1. First numbered item that wraps cleanly onto an indented line for "
        "full clarity.\n"
        "Let me know if anything else is needed."
    )


def test_preserves_code_fences_signatures_quotes_tables_urls_and_indented_blocks() -> None:
    body = (
        "```python\n"
        "result = compute_something_very_long_for_testing_purposes_only_here +\n"
        "another_variable_name_that_starts_lowercase_on_the_next_line\n"
        "```\n\n"
        "~~~text\n"
        "first line inside tilde fence that is over fifty characters long here\n"
        "second line inside tilde fence starting lowercase\n"
        "~~~\n\n"
        "> Quoted text that wraps across seventy-two characters on the first\n"
        "> line and continues with lowercase words on the next line.\n\n"
        "Column A\tColumn B that makes this tabbed line longer than fifty chars\n"
        "value a\tvalue b on the next tabbed row\n\n"
        "| Metric | Description that makes this markdown table row quite long |\n"
        "| revenue | grew twenty percent quarter over quarter |\n\n"
        "Read the document here which is over fifty characters on this line:\n"
        "https://example.com/very/long/path/to/document\n\n"
        "    Indented block outside a list item that exceeds fifty characters\n"
        "    and continues indented with lowercase words.\n\n"
        "-- \n"
        "Rowan Holland writes a very long disclaimer line over fifty characters\n"
        "that continues on the next line after the signature delimiter."
    )

    assert unwrap_hard_wrapped(body) == body


def test_excludes_headers_long_lines_and_signoff_name_lines() -> None:
    headers = (
        "---------- Forwarded message ---------\n"
        "From: Priya Shah <priya@acme.com> sending a long enough header value\n"
        "Date: Mon, 13 Oct 2026 at 11:04\n"
        "Subject: Pricing for 40 seats\n"
        "To: Rowan Holland <rowan@example.com>"
    )
    assert unwrap_hard_wrapped(headers) == headers

    over_100 = "x" * 101 + "\ncontinuation"
    assert unwrap_hard_wrapped(over_100) == over_100

    signoff = (
        "We finished reviewing the revised security questionnaire with our legal\n"
        "team and everything looks ready.\n\n"
        "Thanks again for putting together the whole Q3 forecast for our team,\n"
        "Rowan Holland"
    )
    assert unwrap_hard_wrapped(signoff).endswith(
        "Thanks again for putting together the whole Q3 forecast for our team,\nRowan Holland"
    )


def test_preserves_quote_attribution_for_mail_quoted() -> None:
    reply = (
        "We finished reviewing the revised security questionnaire with our legal\n"
        "team and signed off on the redlines.\n\n"
        "On Mon, 13 Oct 2026 at 15:02, Priya Shah <priya@acme.com> wrote:\n\n"
        "> Hi Rowan,\n"
        "> Can you confirm?"
    )
    unwrapped = unwrap_hard_wrapped(reply)
    fresh, folded = new_text(unwrapped)

    assert folded is True
    assert fresh == (
        "We finished reviewing the revised security questionnaire with our legal "
        "team and signed off on the redlines."
    )


def test_email_format_unwraps_hard_wrapped_plain_and_html_bodies() -> None:
    wrapped = (
        "Hi Priya,\n\n"
        "We finished reviewing the revised security questionnaire with our legal\n"
        "team and signed off on the redlines.\n\n"
        "Best,\n"
        "Rowan"
    )

    plain = to_plain(wrapped)
    rendered = to_html(wrapped)

    assert (
        "We finished reviewing the revised security questionnaire with our legal "
        "team and signed off on the redlines."
    ) in plain
    assert "Best,\nRowan" in plain
    assert (
        "<p>We finished reviewing the revised security questionnaire with our legal "
        "team and signed off on the redlines.</p>"
    ) in rendered
    assert "<p>Best,<br>Rowan</p>" in rendered


@pytest.mark.anyio
async def test_gmail_and_outlook_unwrap_plain_text_messages_on_read() -> None:
    wrapped = (
        "We finished reviewing the revised security questionnaire with our legal\n"
        "team and signed off on the redlines.\n\n"
        "Best,\n"
        "Priya"
    )
    expected = (
        "We finished reviewing the revised security questionnaire with our legal "
        "team and signed off on the redlines.\n\n"
        "Best,\n"
        "Priya"
    )

    google = FakeGoogle()
    g_tokens = google.signed_in("rowan@example.com")
    google.mailbox("rowan@example.com").add(
        Mail(
            thread_id="t1",
            sender="priya@acme.com",
            to="rowan@example.com",
            subject="Review",
            text=wrapped,
        )
    )
    async with httpx.AsyncClient(transport=google) as http:
        g_thread = await gmail.read_thread(http, g_tokens.access_token, "t1")
    assert g_thread.messages[0].text == expected

    raw_plain = (
        "From: priya@acme.com\r\n"
        "To: rowan@example.com\r\n"
        "Subject: Review\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n\r\n"
        f"{wrapped}"
    ).encode()
    microsoft = FakeMicrosoft()
    m_tokens = microsoft.signed_in("rowan@example.com")
    microsoft.mailbox("rowan@example.com").add(OutlookMail.from_raw("m1", "c1", raw_plain))
    async with httpx.AsyncClient(transport=microsoft) as http:
        m_thread = await outlook.read_thread(http, m_tokens.access_token, "c1")
    assert m_thread.messages[0].text == expected
