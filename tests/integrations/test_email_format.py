"""An email's marks: shown as such in its HTML, left out of its plain words, and nothing the body
says becomes HTML of its own."""

from atlas.integrations.email_format import forwarded_html, forwarded_plain, to_html, to_plain

BODY = (
    "Hi Raj,\n\n**Agenda**\n- Goals\n- Data access\n\n1. Intros\n2. Demo\n\n"
    "The [booking link](https://cal.com/dana?x=1&y=2) or https://northwind.io/guide.\n\n"
    "Dana <dana@northwind.io>"
)


def test_marks_show_in_html() -> None:
    shown = to_html(BODY)
    assert "<strong>Agenda</strong>" in shown
    assert "<ul><li>Goals</li><li>Data access</li></ul>" in shown
    assert "<ol><li>Intros</li><li>Demo</li></ol>" in shown
    assert '<a href="https://cal.com/dana?x=1&amp;y=2">booking link</a>' in shown
    assert '<a href="https://northwind.io/guide">https://northwind.io/guide</a>.' in shown


def test_the_body_never_becomes_html_of_its_own() -> None:
    shown = to_html("<script>alert(1)</script> and [x](javascript:alert(1))")
    assert "<script>" not in shown and "&lt;script&gt;" in shown
    assert 'href="javascript' not in shown
    assert "&lt;dana@northwind.io&gt;" in to_html(BODY)


def test_plain_words_leave_the_marks_out() -> None:
    plain = to_plain(BODY)
    assert "**" not in plain
    assert "booking link (https://cal.com/dana?x=1&y=2)" in plain
    assert "- Goals" in plain


def test_a_heading_or_italics_the_model_slips_in_never_reach_anyone_as_symbols() -> None:
    body = "### Next steps\n\nIt's *really* close, _honestly_.\n\nsnake_case_name and 2 * 3 * 4."
    shown, plain = to_html(body), to_plain(body)

    assert "<p><strong>Next steps</strong></p>" in shown
    assert "<em>really</em>" in shown and "<em>honestly</em>" in shown
    assert "###" not in shown and "#" not in plain
    assert "It's really close, honestly." in plain
    assert "snake_case_name and 2 * 3 * 4." in plain
    assert "snake_case_name and 2 * 3 * 4." in shown


def test_the_reps_signature_goes_under_the_body() -> None:
    signature = '<div>Rowan Holland<br>Founder, <a href="https://esoteria.ai">Esoteria</a></div>'

    shown = to_html("Hi Priya,\n\nBest,\nRowan", signature)
    plain = to_plain("Hi Priya,\n\nBest,\nRowan", signature)

    assert shown.index("Best,") < shown.index(signature)
    assert plain.endswith("Best,\nRowan\n\n-- \nRowan Holland\nFounder, Esoteria")
    assert to_plain("Hi", "") == "Hi" and "signature" not in to_html("Hi")


def test_a_campaign_footer_goes_last_as_its_plain_lines() -> None:
    signature = "<div>Rowan Holland</div>"
    footer = 'Acme **Inc** · 1 <Main> St\nNot interested? Reply "stop" and I won\'t email again.'

    shown = to_html("Hi Priya,\n\nBest,\nRowan", signature, footer)
    plain = to_plain("Hi Priya,\n\nBest,\nRowan", signature, footer)

    assert shown.index(signature) < shown.index("Acme **Inc** · 1 &lt;Main&gt; St<br>Not")
    assert plain == f"Hi Priya,\n\nBest,\nRowan\n\n-- \nRowan Holland\n\n{footer}"
    assert "footer" not in to_html("Hi") and to_plain("Hi", "", "") == "Hi"


def test_forwarded_block_goes_below_note_and_signature_and_strips_scripts() -> None:
    fwd_plain = forwarded_plain(
        sender="Priya <priya@acme.com>",
        date="2026-10-09",
        subject="Q3 Numbers",
        to="rowan@example.com",
        cc="sam@acme.com",
        text="Revenue grew 20%.",
    )
    fwd_html = forwarded_html(
        sender="Priya <priya@acme.com>",
        date="2026-10-09",
        subject="Q3 Numbers",
        to="rowan@example.com",
        cc="sam@acme.com",
        original_html="<p>Revenue grew <b>20%</b>.</p><script>alert(1)</script>",
        original_text="Revenue grew 20%.",
    )

    plain = to_plain("FYI below.", "<div>Rowan</div>", forwarded=fwd_plain)
    shown = to_html("FYI below.", "<div>Rowan</div>", forwarded=fwd_html)

    assert plain.index("FYI below.") < plain.index("-- \nRowan") < plain.index("Forwarded message")
    assert "Cc: sam@acme.com" in plain
    assert "Revenue grew 20%." in plain
    assert shown.index("FYI below.") < shown.index("<div>Rowan</div>") < shown.index("forwarded")
    assert "&lt;priya@acme.com&gt;" in shown
    assert "<script>" not in shown and "<b>20%</b>" in shown

    plain_empty_note = to_plain("", "", forwarded=fwd_plain)
    html_empty_note = to_html("", "", forwarded=fwd_html)
    assert plain_empty_note.startswith("---------- Forwarded message ---------")
    assert "<p></p>" not in html_empty_note and "forwarded" in html_empty_note
