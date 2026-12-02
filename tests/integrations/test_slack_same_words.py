"""A message Slack gives back says what was posted when its words are the same, as Slack keeps a
posted message's text: escapes undone, bare addresses linked, names added to mentions."""

import pytest

from atlas.integrations.slack_text import same_words


@pytest.mark.parametrize(
    ("posted", "given"),
    [
        ("Acme & Co sign <Thursday>", "Acme &amp; Co sign &lt;Thursday&gt;"),
        ("The deal: https://acme.com/deal", "The deal: <https://acme.com/deal>"),
        ("Mail priya@acme.com", "Mail <mailto:priya@acme.com|priya@acme.com>"),
        ("See <#C0DEALS>, <@U0SAM>", "See <#C0DEALS|deals>, <@U0SAM|sam>"),
        ("<!here> the <https://acme.com|deck>", "<!here|here> the <https://acme.com|deck>"),
        ("Two\nlines ", "Two\nlines"),
    ],
)
def test_words_slack_gives_back_as_it_keeps_them_are_the_same(posted: str, given: str) -> None:
    assert same_words(posted, given)


@pytest.mark.parametrize(
    ("posted", "given"),
    [
        ("Acme signs Thursday.", "Acme signs Friday."),
        ("Thanks <@U0SAM>", "Thanks <@U0PRIYA|sam>"),
        ("Acme signs Thursday.", "Acme signs Thursday. Updated"),
    ],
)
def test_other_words_are_not_the_same(posted: str, given: str) -> None:
    assert not same_words(posted, given)
