"""The live noise eval scores the tag the user sees and Home's In play, not the work's own card."""

from typing import Any

from evals.noise.live import Scenario, cards_seen, scored


def _work(card_id: str, category: str, financial: str | None = None) -> dict[str, Any]:
    return {
        "id": card_id,
        "title": "Acme pilot: discovery questions",
        "needs_you": True,
        "category": category,
        "financial": {"category": financial} if financial else None,
    }


def _draft(execution_id: str, category: str, cents: int | None) -> dict[str, Any]:
    return {
        "status": "pending",
        "execution_id": execution_id,
        "category": category,
        "financial": {"amount_cents": cents} if cents is not None else None,
        "body": {"kind": "email", "email": {"body": "Here are the discovery questions."}},
    }


def _seen(cards: list[dict[str, Any]], in_play: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "decisions": [],
        "needs_you": cards,
        "items": [],
        "routines": [],
        "questions": 0,
        "calls": [],
        "in_play": in_play,
    }


SEVENTY_K = Scenario(
    "potential-70k",
    [],
    cards_at_most=1,
    every_card_tagged="grow",
    in_play_cents_at_most={"grow": 7_000_000},
)


def test_a_draft_reads_the_tag_on_the_card_the_user_sees_not_its_works_own_card() -> None:
    cards = cards_seen(
        {"cards": [_work("w1", "answer")]}, {"cards": [_draft("w1", "grow", 7_000_000)]}
    )

    assert cards[0]["tags"] == [{"category": "grow", "amount_cents": 7_000_000}]
    assert cards[0]["draft"] == "Here are the discovery questions."


def test_work_with_no_draft_reads_its_own_cards_money_check() -> None:
    cards = cards_seen({"cards": [_work("w1", "answer", financial="grow")]}, {"cards": []})

    assert cards[0]["tags"] == [{"category": "grow", "amount_cents": None}]


def test_a_card_the_user_sees_tagged_answer_is_a_miss_where_grow_is_expected() -> None:
    cards = cards_seen({"cards": [_work("w1", "grow")]}, {"cards": [_draft("w1", "answer", None)]})
    grow = [{"book": "grow", "currency": "USD", "amount_cents": 7_000_000}]

    assert (
        "a card shows 'answer', 'grow' expected" in scored(SEVENTY_K, _seen(cards, grow))["misses"]
    )


def test_one_deal_counted_twice_in_play_is_noise() -> None:
    cards = cards_seen(
        {"cards": [_work("w1", "answer")]}, {"cards": [_draft("w1", "grow", 7_000_000)]}
    )
    doubled = [{"book": "grow", "currency": "USD", "amount_cents": 14_000_000}]
    once = [{"book": "grow", "currency": "USD", "amount_cents": 7_000_000}]

    assert scored(SEVENTY_K, _seen(cards, doubled))["noise"] == [
        "In play grow 14000000, at most 7000000 expected"
    ]
    assert scored(SEVENTY_K, _seen(cards, once)) == {"misses": [], "noise": []}


def test_a_slack_drafts_words_count_with_the_cards_own() -> None:
    slack = {
        "status": "pending",
        "execution_id": "w1",
        "category": "answer",
        "financial": None,
        "body": {
            "kind": "slack",
            "slack": {"text": "I'll call Dana once I know where the import fix stands."},
        },
    }
    cards = cards_seen({"cards": [_work("w1", "answer")]}, {"cards": [slack]})

    assert "import fix" in cards[0]["draft"]


def test_a_requests_body_counts_with_the_cards_own_words() -> None:
    reply = {
        "status": "pending",
        "execution_id": "w1",
        "category": "answer",
        "financial": None,
        "body": {
            "kind": "request",
            "request": {
                "app": "Google",
                "method_id": "drive.replies.create",
                "http_method": "POST",
                "url": "https://www.googleapis.com/drive/v3/files/proposal/comments/c1/replies",
                "body": '{\n  "content": "Approved: the pricing section is fine."\n}',
            },
        },
    }
    cards = cards_seen({"cards": [_work("w1", "answer")]}, {"cards": [reply]})

    assert "Approved: the pricing section is fine." in cards[0]["draft"]


def test_a_change_that_wakes_atlas_more_often_than_allowed_is_noise() -> None:
    typo = Scenario("doc-typo", [], cards_at_most=1, woke_at_most={"Northwind pilot proposal": 1})
    seen = _seen([], [])
    seen["decisions"] = [
        {"subject": "Northwind pilot proposal", "woke": True},
        {"subject": "Northwind pilot proposal", "woke": True},
    ]

    assert scored(typo, seen)["noise"] == ["woke 2 times for 'Northwind pilot proposal', at most 1"]
