"""Memory stored about "the user" reads to the user as "you", and their edits go back about "the
user"."""

import pytest
from _pytest.mark.structures import ParameterSet

from atlas.memory.addressing import as_you, in_its_voice


def _rule(rule: str, *cases: tuple[str, str]) -> list[ParameterSet]:
    return [pytest.param(*case, id=rule) for case in cases]


SHOWN_AS_YOU = [
    *_rule(
        "the-user-reads-as-you",
        ("The user prefers short emails.", "You prefer short emails."),
        ("The user's name is Dana.", "Your name is Dana."),
        ("The user's manager is Sam.", "Your manager is Sam."),
        ("The user is based in Oslo and has two kids.", "You are based in Oslo and have two kids."),
        ("The user usually replies within an hour.", "You usually reply within an hour."),
        ("The user doesn't take calls before 9.", "You don't take calls before 9."),
        ("The user’s team sells to hospitals.", "Your team sells to hospitals."),
        ("The user watches every renewal closely.", "You watch every renewal closely."),
        ("The user goes to Lisbon in May.", "You go to Lisbon in May."),
        ("The user tries to keep Fridays free.", "You try to keep Fridays free."),
        ("The user met Sam at SaaStr.", "You met Sam at SaaStr."),
        ("The user will move to Berlin.", "You will move to Berlin."),
        ("The user likes Sam and hates cold calls.", "You like Sam and hate cold calls."),
        ("The user, Dana Reyes, works at Acme.", "You, Dana Reyes, work at Acme."),
        ("Sam reports to the user.", "Sam reports to you."),
        ("Sam reports to the user and calls weekly.", "Sam reports to you and calls weekly."),
        ("Priya is the user's contact on the deal.", "Priya is your contact on the deal."),
        ("Whose move: the user's.", "Whose move: yours."),
        ("Whose move: the user's — the demo.", "Whose move: yours — the demo."),
        ("Open, both the user's to do: the deck.", "Open, both yours to do: the deck."),
        ("The user's based in Oslo.", "You're based in Oslo."),
        (
            "The user prefers emails and calls before noon.",
            "You prefer emails and calls before noon.",
        ),
        (
            '- The user promised the report: "I promised it by Friday." ([note](../raw/a.md))',
            '- You promised the report: "I promised it by Friday." ([note](../raw/a.md))',
        ),
        ("When the user travels, Sam covers.", "When you travel, Sam covers."),
        ("The user is happy when Sam calls and texts.", "You are happy when Sam calls and texts."),
        ("User prefers concise replies.", "You prefer concise replies."),
    ),
    *_rule(
        "later-words-are-the-users-while-nobody-else-is-named",
        (
            "The user holds an esoteria.ai address ([rowan@example.com](mailto:rowan@example.com))"
            " beside their personal Gmail and works on the desktop app frontend.",
            "You hold an esoteria.ai address ([rowan@example.com](mailto:rowan@example.com))"
            " beside your personal Gmail and work on the desktop app frontend.",
        ),
        ("The user and their wife live in Pune.", "You and your wife live in Pune."),
        ("The user says they will call Sam.", "You say you will call Sam."),
        ("The user lives in Pune and works at Acme.", "You live in Pune and work at Acme."),
    ),
    *_rule(
        "their-stays-once-someone-else-is-named",
        ("The user met Dana and liked their pitch.", "You met Dana and liked their pitch."),
        (
            "The user emails customers about their renewals.",
            "You email customers about their renewals.",
        ),
        ("The user asked a colleague for their notes.", "You asked a colleague for their notes."),
        ("Their briefing says the user is busy.", "Their briefing says you are busy."),
    ),
    *_rule(
        "a-word-listed-after-and-stays",
        (
            "The user sells software and services to banks.",
            "You sell software and services to banks.",
        ),
        (
            "The user talks to buyers and sellers in Europe.",
            "You talk to buyers and sellers in Europe.",
        ),
    ),
    *_rule(
        "the-user-opening-a-clause-is-its-subject",
        ("Nothing yet says how the user knows Priya.", "Nothing yet says how you know Priya."),
        ("Sasha runs the company the user works at.", "Sasha runs the company you work at."),
        ("Lint: no source says the user owns Esoteria", "Lint: no source says you own Esoteria"),
        ("Atlas knows why the user wants it.", "Atlas knows why you want it."),
    ),
    *_rule(
        "the-user-after-a-giving-verb-is-its-object",
        ("Priya emails the user updates.", "Priya emails you updates."),
        ("Atlas sends the user reports weekly.", "Atlas sends you reports weekly."),
        ("Sam gave the user notes on it.", "Sam gave you notes on it."),
    ),
    *_rule(
        "you-in-a-line-naming-the-user-is-atlas",
        ("The user wants you to cc Sam.", "You want Atlas to cc Sam."),
        ("The user likes it when you keep it short.", "You like it when Atlas keeps it short."),
        ("The user wants your drafts short.", "You want Atlas's drafts short."),
    ),
    *_rule(
        "quotes-code-and-links-keep-their-words",
        (
            'The user signs off with "Thanks, the user\'s team".',
            'You sign off with "Thanks, the user\'s team".',
        ),
        (
            "The user promised: “I'll send the user's deck”.",
            "You promised: “I'll send the user's deck”.",
        ),
        (
            "The user calls it 'the user's baby'.",
            "You call it 'the user's baby'.",
        ),
        (
            "[[companies/the-user]] is the user's oldest client.",
            "[[companies/the-user]] is your oldest client.",
        ),
    ),
    *_rule(
        "them-in-a-lesson-is-its-kind-of-card",
        (
            "Podcast guest invitations: bring them quietly or not at all; the user left or "
            "dismissed all five.",
            "Podcast guest invitations: bring them quietly or not at all; you left or dismissed"
            " all five.",
        ),
        (
            "Podcast guest invitations: bring them quietly; the user never answers them.",
            "Podcast guest invitations: bring them quietly; you never answer them.",
        ),
        (
            "Replies drafted to buyers: keep bringing them; the user sends them within the hour.",
            "Replies drafted to buyers: keep bringing them; you send them within the hour.",
        ),
    ),
]
VERBS_THAT_AGREE = [
    *_rule(
        "the-verb-after-its-subject-agrees",
        ("The user focuses on EMEA.", "You focus on EMEA."),
        ("The user runs demos and closes deals.", "You run demos and close deals."),
        ("The user never focuses on SMB.", "You never focus on SMB."),
        ("The user passes leads to Raj.", "You pass leads to Raj."),
        ("The user fixes pricing errors.", "You fix pricing errors."),
        ("The user does yoga on Fridays.", "You do yoga on Fridays."),
        ("The user has two kids.", "You have two kids."),
        ("The user is based in Oslo.", "You are based in Oslo."),
        ("The user was at Acme before.", "You were at Acme before."),
        ("The user carries a quota of 30 deals.", "You carry a quota of 30 deals."),
        ("The user plays tennis on Sundays.", "You play tennis on Sundays."),
        ("The user always says thank you.", "You always say thank you."),
        ("The user runs focus groups.", "You run focus groups."),
        ("The user runs surveys and focus groups.", "You run surveys and focus groups."),
        ("The user's emails are short.", "Your emails are short."),
        ("Emails the user sends are short.", "Emails you send are short."),
        ("Deals the user closes are mostly renewals.", "Deals you close are mostly renewals."),
        ("Sam thinks the user works too much.", "Sam thinks you work too much."),
        ("Priya emails the user updates every Friday.", "Priya emails you updates every Friday."),
        ("Emails the user updates every Friday.", "Emails you updates every Friday."),
        ("Dana met the user there.", "Dana met you there."),
        ("Sam wants to see the user more often.", "Sam wants to see you more often."),
        ("Atlas lets the user have the final say.", "Atlas lets you have the final say."),
        ('The user signs off with "the user focuses".', 'You sign off with "the user focuses".'),
        ("What matters to the user is speed.", "What matters to you is speed."),
        ("People like the user are rare.", "People like you are rare."),
        ("The user does yoga and they go to the gym.", "You do yoga and you go to the gym."),
        ("When the user travels, they want a summary.", "When you travel, you want a summary."),
        ("The user wants it sent to them.", "You want it sent to you."),
        ("The team the user manages sells to banks.", "The team you manage sells to banks."),
        ("The note says the user has two kids.", "The note says you have two kids."),
    ),
    *_rule(
        "a-capitalised-word-after-and-is-a-name",
        ("The user focuses on EMEA and APAC.", "You focus on EMEA and APAC."),
        ("The user works with Dana and Priya.", "You work with Dana and Priya."),
        ("The user sells to Acme and Globex.", "You sell to Acme and Globex."),
    ),
]
STORED_ANOTHER_WAY = {
    "The user’s team sells to hospitals.": "The user's team sells to hospitals.",
    "The user's based in Oslo.": "The user is based in Oslo.",
    "User prefers concise replies.": "The user prefers concise replies.",
    "The user wants you to cc Sam.": "The user wants Atlas to cc Sam.",
    "The user likes it when you keep it short.": "The user likes it when Atlas keeps it short.",
    "The user wants your drafts short.": "The user wants Atlas's drafts short.",
}


@pytest.mark.parametrize(("stored", "shown"), [*SHOWN_AS_YOU, *VERBS_THAT_AGREE])
def test_a_stored_line_reads_to_the_user_as_you(stored: str, shown: str) -> None:
    assert as_you(stored) == shown


@pytest.mark.parametrize(
    ("stored", "shown"),
    [
        case
        for case in [*SHOWN_AS_YOU, *VERBS_THAT_AGREE]
        if case.values[0] not in STORED_ANOTHER_WAY
    ],
)
def test_a_line_saved_as_the_page_showed_it_is_stored_as_it_was(stored: str, shown: str) -> None:
    assert in_its_voice(stored, shown) == stored


@pytest.mark.parametrize(("stored", "another_way"), STORED_ANOTHER_WAY.items())
def test_a_line_shown_as_another_stored_line_is_stored_as_that_one(
    stored: str, another_way: str
) -> None:
    assert in_its_voice(stored, as_you(stored)) == another_way


@pytest.mark.parametrize(
    "stored",
    [
        "Lives in Pune.",
        "Name: Dana",
        "Never email before 8 am; you should wait.",
        "I hate calls before 9.",
        "The users of Acme's app are nurses.",
        "Their product improves the user experience for nurses.",
        "Writes warm, short emails.",
        "",
    ],
)
def test_a_line_that_doesnt_name_the_user_is_shown_as_it_is(stored: str) -> None:
    assert as_you(stored) == stored


@pytest.mark.parametrize(
    ("stored", "shown"),
    [
        (
            "The user met Dana.\n\n    the user's code block (indented)\n",
            "You met Dana.\n\n    the user's code block (indented)\n",
        ),
        (
            "The user met Dana.\n\n~~~\nthe user in a tilde fence\n~~~\n",
            "You met Dana.\n\n~~~\nthe user in a tilde fence\n~~~\n",
        ),
        (
            "The user met Dana. ``the user`` in double backticks.",
            "You met Dana. ``the user`` in double backticks.",
        ),
    ],
)
def test_code_keeps_its_words_however_it_is_written(stored: str, shown: str) -> None:
    assert as_you(stored) == shown
    assert as_you(stored, on_a_page=True) == shown


@pytest.mark.parametrize(
    "stored",
    [
        "The user prefers short emails.",
        "The user's name is Dana.",
        "The user is based in Oslo and has two kids.",
        "The user usually replies within an hour.",
        "The user doesn't take calls before 9.",
        "The user watches every renewal closely.",
        "The user goes to Lisbon in May.",
        "The user tries to keep Fridays free.",
        "The user met Sam at SaaStr.",
        "The user likes Sam and hates Bob.",
        "Sam reports to the user.",
        "Priya is the user's contact on the deal.",
        "Whose move: the user's.",
        "When the user travels, Sam covers.",
        "Nothing yet says how the user knows Priya.",
        "The user misses Lisbon.",
        'The user signs off with "Best, the user".',
    ],
)
def test_a_shown_line_saved_unchanged_is_stored_as_it_was(stored: str) -> None:
    assert in_its_voice(stored, as_you(stored)) == stored


def test_an_edit_to_a_line_shown_as_you_is_stored_about_the_user() -> None:
    stored = "The user prefers short emails."

    assert in_its_voice(stored, "You prefer long emails and reply fast.") == (
        "The user prefers long emails and replies fast."
    )
    assert in_its_voice(stored, "Your manager wants short emails.") == (
        "The user's manager wants short emails."
    )
    assert in_its_voice(stored, "You're based in Oslo.") == "The user is based in Oslo."
    assert in_its_voice(stored, "Sam reports to you.") == "Sam reports to the user."


def test_an_edit_to_a_line_never_shown_as_you_keeps_the_users_words() -> None:
    assert in_its_voice("Lives in Pune.", "You should never email me before 8.") == (
        "You should never email me before 8."
    )


@pytest.mark.parametrize(
    ("stored", "shown"),
    [
        *_rule(
            "the-users-own-marked-word-stays",
            (
                "The user met her in May.\n\n- **You said** (2026-11-16): she is VP Operations.",
                "You met her in May.\n\n- **You said** (2026-11-16): she is VP Operations.",
            ),
        ),
        *_rule(
            "a-senders-quoted-words-stay",
            (
                "Email from Priya Shah to the user.\n\n> Could you send the pricing? Your deck"
                " was great.",
                "Email from Priya Shah to you.\n\n> Could you send the pricing? Your deck was"
                " great.",
            ),
        ),
        *_rule(
            "them-on-someones-page-is-that-person",
            ("The user owes them a reply since 3 Oct.", "You owe them a reply since 3 Oct."),
            (
                "The user has not answered their last two emails.",
                "You have not answered their last two emails.",
            ),
        ),
        *_rule(
            "user-opening-a-line-is-about-users",
            (
                "The user sells them seats.\n\n## Product\n- User numbers doubled last quarter.\n"
                "- User churn is 4% a month.",
                "You sell them seats.\n\n## Product\n- User numbers doubled last quarter.\n"
                "- User churn is 4% a month.",
            ),
            (
                "Dana's assistant is named User. User booked the room. The user agreed.",
                "Dana's assistant is named User. User booked the room. You agreed.",
            ),
        ),
    ],
)
def test_a_page_about_someone_else_keeps_you_and_them_as_written(stored: str, shown: str) -> None:
    assert as_you(stored, on_a_page=True) == shown


def test_thank_you_is_a_phrase_that_names_neither_the_user_nor_atlas() -> None:
    stored = "The user always signs off with thank you."

    assert as_you(stored) == "You always sign off with thank you."
    assert in_its_voice(stored, "You always end with thank you, never thanks.") == (
        "The user always ends with thank you, never thanks."
    )
