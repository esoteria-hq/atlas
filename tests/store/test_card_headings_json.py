"""A tool result is read as its fields where a card's dollar figure must be written: a JSON key is
its value's label, a connector's own shapes (Notion, CRM fields, Stripe's cents) read as what they
are, and JSON nested past any depth, or too large for a float, reads as text and never fails."""

import json
import time
from collections.abc import Callable

import pytest

from atlas.integrations import quickbooks, xero
from atlas.store import card_headings
from atlas.store.card_headings import checked, unwritten_dollars
from atlas.tools.registry import JsonObject

MAIL = {"messages": [{"from": "sam@globex.com", "body": "Hi Sam,\n48k works for us.\nLee"}]}
PATHS = {"files": [{"path": "D:\\backups\\n48213.zip"}]}


@pytest.mark.parametrize(
    "result",
    [
        json.dumps(MAIL, indent=2),
        json.dumps({"response_cut": json.dumps(MAIL, indent=1)}),
        json.dumps({"response_cut": json.dumps(MAIL, indent=1)[:-9]}),
    ],
)
def test_a_line_break_inside_pretty_printed_json_still_breaks_the_line(result: str) -> None:
    assert unwritten_dollars("Globex agreed to $48k", result) == []


@pytest.mark.parametrize(
    "result",
    [
        json.dumps(PATHS, indent=2),
        json.dumps({"response_cut": json.dumps(PATHS, indent=1)}),
        json.dumps({"response_cut": json.dumps(PATHS, indent=1)[:-9]}),
    ],
)
def test_a_backslash_in_pretty_printed_json_stays_a_backslash(result: str) -> None:
    assert unwritten_dollars("Globex agreed to $48k", result) == ["$48k"]


def _notion(name: str, field: dict[str, object]) -> str:
    page = {"object": "page", "id": "1f2e", "properties": {name: {"id": "%3DxY", **field}}}
    return json.dumps({"object": "list", "results": [page]})


@pytest.mark.parametrize(
    ("result", "figure"),
    [
        (_notion("Amount", {"type": "number", "number": 48000}), "$48k"),
        (
            _notion(
                "Deal size",
                {
                    "type": "rich_text",
                    "rich_text": [
                        {"type": "text", "text": {"content": "48000"}, "plain_text": "48000"}
                    ],
                },
            ),
            "$48k",
        ),
        (
            _notion(
                "Deal value", {"type": "formula", "formula": {"type": "number", "number": 48000}}
            ),
            "$48,000",
        ),
        (json.dumps({"value": [{"name": "Globex", "estimatedvalue": 48000}]}), "$48k"),
        (json.dumps({"value": [{"totalamount": 12450.0, "budgetamount": 50000}]}), "$12,450"),
        (json.dumps({"properties": {"annualrevenue": "2500000"}}), "$2.5M"),
        (json.dumps({"properties": {"recurringrevenueamount": "36000"}}), "$36k"),
        (json.dumps({"properties": {"dealvalue": "25000"}}), "$25k"),
        (json.dumps({"fields": [{"name": "Contract value", "value": "64000"}]}), "$64k"),
        (json.dumps({"object": "invoice", "amount_due": 249900, "currency": "usd"}), "$2,499"),
        (
            json.dumps({"total": 48000.0, "line_items": [{"item": "Seats", "quantity": 120}]}),
            "$48k",
        ),
        (json.dumps({"total": 2150, "items": [{"sku": "A1", "price": 1000}]}), "$2,150"),
        (
            json.dumps({"currency": "USD", "total": 2150, "data": [{"sku": "A1", "price": 1000}]}),
            "$2,150",
        ),
    ],
)
def test_an_amount_in_a_connectors_own_json_shape_vouches(result: str, figure: str) -> None:
    assert unwritten_dollars(f"Globex is worth {figure}", result) == []


@pytest.mark.parametrize(
    ("result", "invented"),
    [
        (_notion("Employees", {"type": "number", "number": 4800}), "$4,800"),
        (json.dumps({"total": 1250, "results": []}), "$1,250"),
        (json.dumps({"total": 48000, "data": [{"id": 1}]}), "$48k"),
        (json.dumps({"total_users": 4800, "plan": "Enterprise"}), "$4,800"),
        (json.dumps({"fields": [{"name": "Employees", "value": "4800"}]}), "$4,800"),
        (json.dumps({"name": "Globex", "value": 48000, "id": 1}), "$48k"),
        (json.dumps({"name": "Headcount", "value": 48000}), "$48k"),
        (json.dumps({"series": [{"name": "Jan", "value": 48000}]}), "$48k"),
        (json.dumps({"rows": [{"metricValues": [{"value": "48213"}]}]}), "$48,213"),
        (json.dumps({"properties": {"accountnumbervalue": "48213"}}), "$48k"),
        (json.dumps({"object": "invoice", "amount_due": 249900, "currency": "usd"}), "$249,900"),
    ],
)
def test_a_count_or_cents_in_a_connectors_json_is_not_dollars(result: str, invented: str) -> None:
    assert unwritten_dollars(f"Globex is worth {invented}", result) == [invented]


STRIPE = {"id": "in_1Qx", "object": "invoice", "currency": "usd", "livemode": True}


@pytest.mark.parametrize(
    ("result", "figure", "invented"),
    [
        ({"object": "opportunity", "amount": 4800000, "currency": "USD"}, "$4.8M", "$48,000"),
        ({**STRIPE, "total": 1250000, "discounts": [], "lines": {"data": []}}, "$12,500", "$1.25M"),
        (
            {"object": "balance", "livemode": False, "available": [{"amount": 4800000}]},
            "$48,000",
            "$4.8M",
        ),
        (
            {
                **STRIPE,
                "object": "event",
                "data": {"previous_attributes": {"plan": {"amount": 990000}}},
            },
            "$9,900",
            "$990k",
        ),
        (
            {**STRIPE, "object": "price", "unit_amount_decimal": "4800000"},
            "$48,000",
            "$4.8M",
        ),
        (
            {"invoice": {"object": "invoice", "total": 480000, "currency_code": "USD"}},
            "$4,800",
            "$480k",
        ),
        ({"payment": {"amount_money": {"amount": 480000, "currency": "USD"}}}, "$4,800", "$480k"),
    ],
)
def test_an_amount_in_cents_reads_as_dollars_only_where_its_api_writes_cents(
    result: JsonObject, figure: str, invented: str
) -> None:
    source = json.dumps(result, indent=1)

    assert unwritten_dollars(f"Globex is worth {figure}", source) == []
    assert unwritten_dollars(f"Globex is worth {invented}", source) == [invented]


@pytest.mark.parametrize(
    "answer",
    [
        xero.in_money({"Invoices": [{"CurrencyCode": "CZK", "Total": 48000.0}]}),
        quickbooks.in_money({"Invoice": {"CurrencyRef": {"value": "TWD"}, "TotalAmt": 48000.0}}),
    ],
)
def test_an_amount_a_finance_app_shows_in_another_currency_never_vouches(answer: object) -> None:
    result = json.dumps({"app": "xero", "accounts": [{"account": "Globex", "response": answer}]})

    assert unwritten_dollars("Globex owes $48k", result) == ["$48k"]


def test_cents_in_another_currency_never_vouch_for_dollars() -> None:
    balance = {"object": "balance", "livemode": False, "available": [{"amount": 4800000}]}
    available = {"amount": 4800000, "currency": "eur"}
    source = json.dumps({**balance, "available": [available]})

    assert unwritten_dollars("$48,000 is available", source) == ["$48,000"]


def _deep(depth: int, read: Callable[[], list[str]]) -> list[str]:
    return _deep(depth - 1, read) if depth else read()


@pytest.mark.parametrize("depth", [600, 1000, 5000])
@pytest.mark.parametrize("opener", ["[", '{"a":'])
def test_json_nested_past_any_depth_reads_as_text(opener: str, depth: int) -> None:
    closer = "]" if opener == "[" else "}"
    body = "Budget: 48000\n" + opener * depth + "1" + closer * depth
    email = json.dumps({"subject": "Pilot", "body": body})

    assert _deep(150, lambda: unwritten_dollars("Pilot at $48k", email)) == []
    assert _deep(150, lambda: unwritten_dollars("Pilot at $94k", email)) == ["$94k"]


def test_lines_that_each_open_json_past_any_depth_read_in_a_straight_line() -> None:
    source = "Budget: 48000\n" + "[\n1,\n" * 80_000

    start = time.perf_counter()
    found = unwritten_dollars("Pilot at $48k, not $94k", source)
    # Decoding again from every later "[" line after the first ran out of depth took 42 s on
    # these 400 KB; read once, they take well under a second. The bound leaves room for a busy
    # machine.
    assert time.perf_counter() - start < 20
    assert found == ["$94k"]


@pytest.mark.parametrize("line", ["{\n", '{\n"a"\n', "    {\n        return 1;\n"])
def test_lines_that_open_json_and_never_finish_it_read_in_a_straight_line(line: str) -> None:
    source = "Budget: 48000\n" + line * (400_000 // len(line))

    start = time.perf_counter()
    found = unwritten_dollars("Pilot at $48k, not $94k", source)
    # Each failed read counted the lines from the source's start for its error: 400 KB of "{"
    # lines took 21 s. The bound leaves room for a busy machine.
    assert time.perf_counter() - start < 5
    assert found == ["$94k"]


def test_an_amount_too_large_for_a_float_reads_as_no_figure() -> None:
    invoice = '{\n"object": "invoice", "currency": "usd", "amount": 1' + "0" * 400 + "\n}"

    assert unwritten_dollars("Globex owes $48k", invoice) == ["$48k"]
    assert checked("Globex owes $48k", invoice) is None


def test_a_check_that_fails_inside_refuses_the_figure_and_never_throws(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(*_: object) -> list[float]:
        raise ValueError("a source no rule foresaw")

    monkeypatch.setattr(card_headings, "_figures", broken)

    assert unwritten_dollars("Globex owes $48k and $12,000", "Budget: 48000") == [
        "$48k",
        "$12,000",
    ]
    assert checked("Globex owes $48k", "Budget: 48000") is None
    assert checked("Reply to Globex", "Budget: 48000") == "Reply to Globex"
    assert "a source no rule foresaw" in caplog.text
