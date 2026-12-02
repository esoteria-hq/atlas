"""Reading a write-up's answer into parts: promises keep their conditions, risks say whether
someone in the meeting raised them, and nothing is shown as said that the transcript doesn't
say; the moments worth finding are the transcript's, two at most and each short."""

from atlas.api.write_up_parts import checked
from atlas.store.write_ups import Promise, Risk, Unbacked, Unread

TRANSCRIPT: list[dict[str, object]] = [
    {"at_sec": 12.0, "speaker": "You", "text": "If legal signs off, I'll send the order form."},
    {"at_sec": 40.0, "speaker": "Priya", "text": "Our budget freezes at the end of the quarter."},
    {"at_sec": 75.0, "speaker": "Priya", "text": "I will confirm the board date next week."},
]
UNREAD = Unread("w1", "m1", "## Outcome\nPriya takes it to the board.", TRANSCRIPT)


def test_promises_keep_their_condition_and_only_the_users_own_say_who_does_them() -> None:
    parts = checked(
        UNREAD,
        {
            "summary": "Priya takes it to the board.",
            "decisions": [],
            "risks": [],
            "promises": [
                {
                    "whose": "user",
                    "who": "Priya",
                    "task": "Send the order form",
                    "quote": "I'll send the order form",
                    "condition": "if legal signs off",
                    "due": None,
                    "doer": "atlas",
                    "needs": "The signed order form",
                },
                {
                    "whose": "theirs",
                    "who": "Priya",
                    "task": "Confirm the board date",
                    "quote": "I will confirm the board date next week",
                    "condition": None,
                    "due": "next week",
                    "doer": "atlas",
                    "needs": "Which board?",
                },
            ],
        },
    )

    assert parts.promises == [
        Promise(
            whose="user",
            who="Priya",
            task="Send the order form",
            quote="I'll send the order form",
            condition="if legal signs off",
            due=None,
            doer="atlas",
            needs="The signed order form",
        ),
        Promise(
            whose="theirs",
            who="Priya",
            task="Confirm the board date",
            quote="I will confirm the board date next week",
            condition=None,
            due="next week",
            doer=None,
            needs=None,
        ),
    ]


def test_a_said_risk_keeps_its_words_and_an_unbacked_one_is_atlass_reading() -> None:
    parts = checked(
        UNREAD,
        {
            "summary": "",
            "decisions": [],
            "risks": [
                {
                    "text": "The budget may freeze before the deal closes.",
                    "basis": "said",
                    "quote": "Our budget freezes at the end of the quarter",
                },
                {
                    "text": "Legal may not sign off in time.",
                    "basis": "said",
                    "quote": "legal will never sign this quarter",
                },
                {
                    "text": "Nobody owns the security review.",
                    "basis": "inferred",
                    "quote": "the security review",
                },
                {"text": " ", "basis": "inferred", "quote": None},
            ],
            "promises": [],
        },
    )

    assert parts.risks == [
        Risk(
            "The budget may freeze before the deal closes.",
            "said",
            "Our budget freezes at the end of the quarter",
        ),
        Risk("Legal may not sign off in time.", "inferred", None),
        Risk("Nobody owns the security review.", "inferred", None),
    ]
    assert parts.unbacked == []


def test_a_promise_whose_words_arent_in_the_transcript_is_taken_out_and_listed() -> None:
    parts = checked(
        UNREAD,
        {
            "summary": "",
            "decisions": [],
            "risks": [],
            "promises": [
                {
                    "whose": "user",
                    "who": "Priya",
                    "task": "Share the security review",
                    "quote": "send over the security review today",
                    "condition": None,
                    "due": None,
                    "doer": "atlas",
                    "needs": None,
                }
            ],
        },
    )

    assert parts.promises == []
    assert parts.unbacked == [Unbacked("actions", "Share the security review")]


def test_a_moment_is_kept_only_when_the_transcript_says_it_two_at_most() -> None:
    parts = checked(
        UNREAD,
        {
            "summary": "",
            "decisions": [],
            "risks": [],
            "promises": [],
            "moments": [
                {
                    "ask": "Where did Priya say the budget freezes?",
                    "quote": "Our budget freezes at the end of the quarter",
                },
                {"ask": "Where did they talk about price?", "quote": "the price is too high"},
                {"ask": "Where did Priya promise the board date?", "quote": "confirm the board"},
                {"ask": "Where did I mention legal?", "quote": "If legal signs off"},
            ],
        },
    )

    # The transcript's words back each moment kept; the second has none, and two is the most.
    assert parts.moments == [
        "Where did Priya say the budget freezes?",
        "Where did Priya promise the board date?",
    ]


def test_a_reading_with_nothing_worth_finding_keeps_no_moments() -> None:
    parts = checked(
        UNREAD, {"summary": "", "decisions": [], "risks": [], "promises": [], "moments": []}
    )

    assert parts.moments == []


def test_a_long_moment_is_left_out() -> None:
    parts = checked(
        UNREAD,
        {
            "summary": "",
            "decisions": [],
            "risks": [],
            "promises": [],
            "moments": [
                {
                    "ask": "Where did Priya explain in detail why the budget freezes at the end of"
                    " the quarter and what that means for the renewal and the pilot?",
                    "quote": "Our budget freezes at the end of the quarter",
                },
                {"ask": "Where did Priya say the budget freezes?", "quote": "budget freezes"},
            ],
        },
    )

    # Said word for word, a moment stays short.
    assert parts.moments == ["Where did Priya say the budget freezes?"]
