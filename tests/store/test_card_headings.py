"""A card's heading as Atlas wrote it is kept tidied, or refused: never an address, a machine word,
Atlas as its subject, or a dollar figure written nowhere in what the card came from."""

import json
import time
from collections.abc import Callable

import pytest

from atlas.store import card_headings
from atlas.store.card_headings import (
    MOST_CHARS,
    checked,
    other_money,
    source_of,
    unwritten_dollars,
)
from atlas.tools.registry import JsonObject

CHAT = "Priya: the pilot is $30,000 for the year. Globex renewal is 12.5k. Seats: 25."
WOKEN = (
    "What changed: slack.thread · sam@acme.com (Slack), connection_id"
    ' 47513d2b61414931b707e4d04026125d · "C0DEAL:1791558000.000100" · version Figures, noticed'
    " Friday, October 09, 2026, 15:00 (UTC; the user's timezone is unknown)."
)


def test_a_good_heading_is_kept_as_written() -> None:
    assert checked("Reply to Priya to lock in the $30k pilot", CHAT) == (
        "Reply to Priya to lock in the $30k pilot"
    )


@pytest.mark.parametrize(
    ("written", "kept"),
    [
        ("**Reply to Priya** about the pilot.", "Reply to Priya about the pilot"),
        ("move the Globex call — Friday works", "Move the Globex call, Friday works"),
        ("  Tell   #deals the pilot is signed!  ", "Tell #deals the pilot is signed"),
        ("### Reply to Priya", "Reply to Priya"),
        ("Priya’s team wants the SOC 2 report", "Priya's team wants the SOC 2 report"),
    ],
)
def test_marks_dashes_and_stops_are_tidied(written: str, kept: str) -> None:
    assert checked(written, CHAT) == kept


def test_a_heading_past_its_length_is_refused_never_cut() -> None:
    long = "Send Priya the revised pilot terms with the security review notes and the SOC 2 report"

    assert len(long) > MOST_CHARS
    assert checked(long, CHAT) is None


def test_a_number_that_isnt_money_never_vouches_for_a_dollar_figure() -> None:
    chat = "The review is on Oct 14 at 2:30 with 25 people."

    for invented in ("$14", "$2", "$25"):
        assert checked(f"Close the {invented} add-on", chat) is None, invented
    assert checked("Close the $1,200 add-on", "It costs 1,200 a year.") == (
        "Close the $1,200 add-on"
    )


@pytest.mark.parametrize(
    ("text", "invented"),
    [
        ("The approved $48k PO is ready to invoice.", "$48k"),
        ("Renewal worth $2k due", "$2k"),
        ("Pay $9.", "$9"),
    ],
)
def test_what_woke_the_work_never_vouches_for_a_dollar_figure(text: str, invented: str) -> None:
    assert unwritten_dollars(text, WOKEN) == [invented]


def test_an_id_that_runs_into_letters_is_not_money() -> None:
    source = "connection_id 47513d2b61414931b707e4d04026125d"

    assert unwritten_dollars("The approved $48k PO is ready to invoice.", source) == ["$48k"]
    assert checked("Close the $30k add-on", "Ship 30kg by Friday.") is None
    assert checked("Close the $48k add-on", "amount: 48000") == "Close the $48k add-on"


def test_a_comma_after_a_number_never_groups_it() -> None:
    source = "Seats: 9, desks: 4."

    assert checked("Pay $9 now", source) is None
    assert checked("Close the $1,200 add-on", "It costs 1,200, billed yearly.") == (
        "Close the $1,200 add-on"
    )


@pytest.mark.parametrize(
    "date",
    [
        "noticed Friday, October 09, 2026",
        "due 9 Oct 2026",
        "due 2026-10-09",
        "due Oct 9th, 2026",
        "sent 10/09/2026",
        "due 2026/10/09",
    ],
)
def test_the_year_of_a_written_date_is_not_money(date: str) -> None:
    assert checked("Renew at $2k", date) is None
    assert checked("Renew at $2,026", date) is None
    assert checked("Renew at $48k", f"{date}, amount: 48000") == "Renew at $48k"


@pytest.mark.parametrize(
    "source",
    [
        "issue 22222222-2222-4222-8222-222222222222 moved",
        "issue 22222222-2222-4222-8222-22222222222A moved",
        "issue ENG-2222 moved",
        "SKU-2100 is back in stock",
        "issue AB12-2222 moved",
        "plan Q3-2026 is out",
    ],
)
def test_an_issue_id_is_not_money(source: str) -> None:
    assert unwritten_dollars("Renewal worth $2k is due", source) == ["$2k"]
    assert checked("Renewal worth $2k is due", source) is None


@pytest.mark.parametrize("source", ["see PR #4521", "Order #4500 shipped"])
def test_a_number_after_a_hash_is_not_money(source: str) -> None:
    assert unwritten_dollars("Renewal worth $4.5k is due", source) == ["$4.5k"]
    assert checked("Renew at $4.5k", f"{source}, total $4,500") == "Renew at $4.5k"


@pytest.mark.parametrize(
    "source",
    ["the 2026 renewal", "Q4 2026 numbers", "signed in 2025", "FY2026 plan", "Budget 2026 review"],
)
def test_a_bare_year_is_not_money(source: str) -> None:
    assert unwritten_dollars("Renewal worth $2k is due", source) == ["$2k"]
    assert checked("Renew at $2.0k", source) is None
    assert checked("Renew at $48k", f"{source}, amount: 48000") == "Renew at $48k"


@pytest.mark.parametrize(
    "source", ["amount: 2000", "budget: 2,000", "the price is 2000", "total 2000 USD", "$2000"]
)
def test_an_amount_in_the_years_still_vouches(source: str) -> None:
    assert checked("Renew at $2k", source) == "Renew at $2k"


@pytest.mark.parametrize(
    "source", ["see https://acme.com/orders/48213/view", "see www.acme.com/orders/48213"]
)
def test_a_number_in_a_web_address_is_not_money(source: str) -> None:
    assert unwritten_dollars("The $48k order shipped", source) == ["$48k"]
    assert checked("Ship the $48k order", f"{source} amount: 48000") == "Ship the $48k order"


@pytest.mark.parametrize(
    ("source", "figure"),
    [
        ("see https://acme.com/orders?ids=48213,48214", "$48,214"),
        ("see https://acme.com/orders#rows=1,48213", "$48k"),
    ],
)
def test_a_number_after_a_comma_in_a_web_address_is_not_money(source: str, figure: str) -> None:
    assert unwritten_dollars(f"Ship the order worth {figure}", source) == [figure]


def test_an_amount_in_the_cell_after_a_link_still_vouches() -> None:
    sheet = (
        "Sheet: Pipeline\nDeal,Link,Amount\n"
        "Acme,https://crm.acme.com/d/1,12500\nGlobex,https://crm.acme.com/d/2,48000"
    )

    for source in (sheet, json.dumps({"name": "Pipeline.xlsx", "text": sheet})):
        assert unwritten_dollars("Renewals worth $12,500 and $48k", source) == []
    assert unwritten_dollars("Renewal worth $950", "Link,Amount\nhttps://x.io/deal/77,$950") == []


@pytest.mark.parametrize(
    ("body", "figure"),
    [
        ("Details: https://acme.com/r/1\n$2,000 for the renewal", "$2,000"),
        ("Hi Sam,\nTotal due: 2000\nThanks", "$2,000"),
        ("Invoice 77\nAmount: 1999", "$1,999"),
    ],
)
def test_an_amount_on_its_own_line_of_a_tool_result_still_vouches(body: str, figure: str) -> None:
    source = json.dumps({"thread_id": "t1", "messages": [{"from": "sam@acme.com", "body": body}]})

    assert unwritten_dollars(f"Renewal worth {figure} is due", source) == []
    assert unwritten_dollars("Renewal worth $3k is due", source) == ["$3k"]


def test_a_timestamp_is_not_money() -> None:
    assert unwritten_dollars("Close the $1.8b deal", "ts 1791558000") == ["$1.8b"]
    assert checked("Close the $1.8b deal", "ts 1791558000, value $1.8b") == ("Close the $1.8b deal")


@pytest.mark.parametrize(
    "result",
    [
        {"amount": 2000},
        {"amount": "2000"},
        {"properties": {"amount": "2000.00"}},
        {"text": json.dumps({"amount": "2000"})},
    ],
)
def test_an_amount_in_a_tool_result_still_vouches(result: object) -> None:
    source = json.dumps(result)

    assert unwritten_dollars("Renewal worth $2,000", source) == []
    assert unwritten_dollars("Renewal worth $48k", json.dumps({"amount": 48000})) == []
    assert unwritten_dollars("Renewal worth $3k", source) == ["$3k"]


def test_a_year_in_a_tool_result_is_not_money() -> None:
    source = json.dumps({"dealname": "2026 Renewal", "closedate": "2026", "amount": "500"})

    assert unwritten_dollars("Renewal worth $2k", source) == ["$2k"]


def test_a_space_after_the_dollar_sign_still_vouches() -> None:
    assert unwritten_dollars("Renewal worth $2,000", "Renewal at $ 2000") == []
    assert unwritten_dollars("Renewal worth $3,000", "Renewal at $ 2000") == ["$3,000"]


def test_a_figure_in_millions_or_billions_is_read_at_its_scale() -> None:
    assert unwritten_dollars("A $48 million deal", "Widgets are $48 each.") == ["$48 million"]
    assert unwritten_dollars("A $1.2 billion fund", "Fund size: $1.2B") == []
    assert unwritten_dollars("A $48 thousand deal", "Deal size: 48k") == []


def test_a_scale_on_the_next_line_never_scales_a_figure() -> None:
    assert unwritten_dollars("The fee is $480\nM&A review is next", "Fee: $480 flat") == []
    assert unwritten_dollars("A $480M deal", "Fee: $480\nM&A review is next") == ["$480M"]
    assert unwritten_dollars("A $480M deal", "Fee: 480\nM&A review is next") == ["$480M"]


@pytest.mark.parametrize(
    "source",
    [
        "Amount:      2000",
        "amount\t2000",
        "| Amount | 2000 |",
        "amount - 2000",
        "Total due: 2000",
        "Amount (USD): 2000",
        "amount_usd: 2000",
        "ARR: 2000",
        "MRR = 2000",
        "Revenue: 2000",
        "Balance: 2000",
        "Payment: 2000",
        "Subtotal: 2000",
        "amounts: 2000",
    ],
)
def test_a_labelled_amount_in_the_years_vouches(source: str) -> None:
    assert unwritten_dollars("Renewal worth $2k is due", source) == []
    assert unwritten_dollars("Renewal worth $3k is due", source) == ["$3k"]


@pytest.mark.parametrize(
    "source",
    [
        "Deal: 2026 Renewal - Acme",
        "Deal - 2026 renewal",
        "Arrival: 2026",
        "Feedback: 2026",
        "amount: 5\nclose date: 2026",
    ],
)
def test_a_year_that_starts_a_name_or_follows_another_word_is_not_money(source: str) -> None:
    assert unwritten_dollars("Renewal worth $2k is due", source) == ["$2k"]


def test_a_labelled_year_with_the_next_line_still_vouches() -> None:
    source = "amount: 2000\nstage: closed won"

    assert unwritten_dollars("Renewal worth $2k is due", source) == []


def test_the_first_year_of_a_range_is_not_a_label_for_the_second() -> None:
    assert unwritten_dollars("Budget worth $2k", "Budget 2025-2026") == ["$2k"]


@pytest.mark.parametrize(
    "source", ["see acme.com/orders/48213", "docs at app.acme.io/deals/48213/view"]
)
def test_a_number_in_a_web_address_without_a_scheme_is_not_money(source: str) -> None:
    assert unwritten_dollars("The $48k order shipped", source) == ["$48k"]
    assert unwritten_dollars("The $48k order shipped", f"{source}, amount: 48000") == []


@pytest.mark.parametrize("link", ["https://acme.com/i/1", "www.acme.com/i/1", "acme.com/i/1"])
def test_an_amount_after_a_web_address_in_compact_json_still_vouches(link: str) -> None:
    compact = json.dumps({"link": link, "total": "12500"}, separators=(",", ":"))
    source = json.dumps({"content": compact})

    assert unwritten_dollars("Renewal worth $12,500", source) == []
    assert unwritten_dollars("Renewal worth $13,500", source) == ["$13,500"]


@pytest.mark.parametrize(
    "source", ["e.g. 3.5k a seat", "priced at 3.5k/seat", "renews at 1,200.00/yr"]
)
def test_prose_with_dots_and_slashes_still_vouches(source: str) -> None:
    figure = "$1,200" if "1,200" in source else "$3.5k"

    assert unwritten_dollars(f"Renew at {figure}", source) == []


def test_a_range_and_a_plain_amount_still_vouch() -> None:
    source = "Budget 30,000-40,000, amount: 48000"

    assert unwritten_dollars("Between $30,000 and $40,000, or $48k", source) == []
    assert checked("Budget $30k-$40k", "Budget $30k-$40k this year") == "Budget $30k-$40k"


@pytest.mark.parametrize(
    ("source", "invented"),
    [
        ("Call Sam at +1 415 555 2000", "$2k"),
        ("Acme Inc, 500 Howard St, San Francisco, CA 94105", "$94k"),
        ("Ship to 4821 Main St", "$4.8k"),
        ("Standup moved to 1430", "$1.4k"),
        ("Upgrade to version 3000", "$3k"),
        ("Order 48213 shipped", "$48k"),
        ("Budget: 2025-2026", "$2k"),
        (json.dumps({"body": "Orders:\n48213\n48214"}), "$48k"),
        (json.dumps({"body": "Acme Inc\nSan Francisco, CA\n94105"}), "$94k"),
        (json.dumps({"body": "Total:\n2026 was a good year"}), "$2k"),
        (json.dumps({"body": "Total:\n2026"}), "$2k"),
        (json.dumps({"body": "Budget -\n2026\nPlanning notes"}), "$2k"),
        ("{'url': 'https://acme.com/o/48213', 'name': 'Acme'}", "$48k"),
    ],
)
def test_a_number_with_no_money_mark_or_label_is_not_money(source: str, invented: str) -> None:
    assert unwritten_dollars(f"Close the {invented} deal", source) == [invented]


@pytest.mark.parametrize(
    ("source", "invented"),
    [
        (r"D:\backups\n48213.zip", "$48k"),
        (r"C:\Revenue\t2026\q4.xlsx", "$2k"),
        (r"print('Total:\n2026')", "$2k"),
        (json.dumps({"path": r"D:\backups\n48213.zip"}), "$48k"),
        (json.dumps({"path": r"C:\Revenue\t2026\q4.xlsx"}), "$2k"),
    ],
)
def test_a_backslash_that_isnt_a_line_break_never_starts_a_line(source: str, invented: str) -> None:
    assert unwritten_dollars(f"Close the {invented} deal", source) == [invented]


@pytest.mark.parametrize(
    "source",
    [
        "see https://acme.com/a,b/48213",
        "see https://acme.com/a,b?ids=1,48213",
        '{"url":"https:\\/\\/acme.com\\/orders\\/48213"}',
    ],
)
def test_a_number_anywhere_in_a_web_address_is_not_money(source: str) -> None:
    assert unwritten_dollars("Ship the order worth $48k", source) == ["$48k"]


@pytest.mark.parametrize(
    ("sheet", "figure"),
    [
        ("Deal,Link,Amount\nAcme,https://crm.acme.com/d?id=1,12500", "$12,500"),
        ("Link,Amount\nhttps://crm.acme.com/d/1,2000", "$2,000"),
        ("| Item | Amount |\n|---|---|\n| Seats | 2000 |", "$2,000"),
        ("Item\tValue\nSeats\t40\nTotal\t1999", "$1,999"),
    ],
)
def test_an_amount_under_its_column_header_still_vouches(sheet: str, figure: str) -> None:
    for source in (sheet, json.dumps({"name": "Pipeline.xlsx", "text": sheet})):
        assert unwritten_dollars(f"Renewal worth {figure} is due", source) == []
        assert unwritten_dollars("Renewal worth $3k is due", source) == ["$3k"]


def test_a_row_of_cells_from_a_sheet_reads_under_its_header() -> None:
    rows = {"values": [["Deal", "Amount"], ["Acme", "12500"], ["Globex", 2000]]}

    assert unwritten_dollars("Renewals worth $12,500 and $2k", json.dumps(rows)) == []


@pytest.mark.parametrize(
    ("sheet", "figure"),
    [
        (json.dumps({"values": [["Deal", "Amount", "Notes"], ["Acme", "12500"]]}), "$12,500"),
        ("Deal,Amount,\nAcme,12500,", "$12,500"),
        ("Deal,Amount\n\nAcme,12500", "$12,500"),
        ("Deal,Stage,Amount\nAcme,Won,\nGlobex,Open,12500", "$12,500"),
        ("Item,Unit Price\nLaptop,1200", "$1,200"),
        ("Plan\tSeat Price\nTeam\t1200", "$1,200"),
        ("Part,Unit Cost\nPanel,1200", "$1,200"),
        ("Month,Sales\nJan,48000", "$48k"),
        ("Category,Expenses\nTravel,4800", "$4,800"),
        ("Date,Description,Debit,Credit\n2026-11-03,AWS,4800,", "$4,800"),
        ("Account,Bookings\nGlobex,48000", "$48k"),
        ("Account,Net Revenue\nGlobex,48000", "$48k"),
        ("Account,Contract\nGlobex,48000", "$48k"),
        ("Account,Quote\nGlobex,18000", "$18k"),
        ("Deal | Amount\n--- | ---\nAcme | 12500", "$12,500"),
        ("Metric,Jan,Feb\nRevenue,12000,15000", "$15k"),
    ],
)
def test_an_amount_in_a_sheet_as_people_and_apis_write_it_vouches(sheet: str, figure: str) -> None:
    assert unwritten_dollars(f"Renewal worth {figure} is due", sheet) == []


@pytest.mark.parametrize(
    ("source", "invented"),
    [
        ("Sam Lee\nHead of Revenue, Globex\n2450 Mission St, San Francisco", "$2,450"),
        ("Region,Q1,Q2\nWest,48,213", "$48,213"),
        ("Account,Contract ID\nGlobex,48213", "$48k"),
        ("Deal,Amount\nAcme,12500\nThanks,\nSam\n4821 Commerce Dr", "$4,821"),
    ],
)
def test_a_line_that_only_looks_like_a_sheet_never_vouches(source: str, invented: str) -> None:
    assert unwritten_dollars(f"Renewal worth {invented} is due", source) == [invented]


def test_a_wide_sheet_reads_in_a_straight_line() -> None:
    header = ",".join(f"Region {cell}" for cell in range(24_000)) + ",Amount"
    sheet = header + "\n" + "1,2\n" * 24_000

    start = time.perf_counter()
    unwritten_dollars("Renewal worth $48k is due", sheet)
    # Reading the header's money columns again for every row took 37 s for a 16,000-cell header
    # over 16,000 rows; read once, these take well under a second. The bound leaves room for a
    # busy machine.
    assert time.perf_counter() - start < 20


@pytest.mark.parametrize(
    "sheet",
    ["Deal,Year,Amount\nAcme,2026,1200", "Account\tClose year\nAcme\t2026", "Deal year\t2026"],
)
def test_a_year_in_a_sheet_is_not_money(sheet: str) -> None:
    assert unwritten_dollars("Renewal worth $2k is due", sheet) == ["$2k"]


@pytest.mark.parametrize(
    ("source", "figure"),
    [
        ("Budget for 2026: 2000", "$2,000"),
        ("Total (2026): 1999", "$1,999"),
        ("Amount 2 (USD): 2000", "$2,000"),
        ("amount: 2000 per year", "$2,000"),
        ("Price: 2000 a seat", "$2,000"),
        ("It costs 1999 per seat", "$1,999"),
        ("The renewal is priced at 2000", "$2,000"),
        ("budget 15000 for the pilot", "$15k"),
        ("They're at 48000 ARR", "$48k"),
        ("Total due:\u00a02000", "$2,000"),
        ('{"amount":2000}', "$2,000"),
        ('{"dealAmount": "12500"}', "$12,500"),
        ('{"UnitPrice": 1200.5}', "$1,200.50"),
        ('{"price_per_seat": 1200}', "$1,200"),
        ('{"deal_size": 48000}', "$48k"),
        ("discount: 2000", "$2,000"),
        ("Item,USD\nLaptop,12000", "$12k"),
        ("{'url': 'https://acme.com/o?ids=1,2', 'amount': 12500}", "$12,500"),
    ],
)
def test_a_labelled_or_priced_amount_vouches(source: str, figure: str) -> None:
    assert unwritten_dollars(f"Renewal worth {figure} is due", source) == []
    assert unwritten_dollars("Renewal worth $3k is due", source) == ["$3k"]


@pytest.mark.parametrize(
    ("source", "figure"),
    [
        ("**Budget:** 50000\n**Timeline:** Q1", "$50k"),
        ("*Deal size:* 40000", "$40k"),
        ("Budget: **50000**", "$50k"),
        ("Budget: ~50000", "$50k"),
        ("Budget: about 50000", "$50k"),
        ("Budget — 50000", "$50k"),
        ("They're currently paying 36000 annually for the old tool.", "$36k"),
        ("They pay 36000 a year.", "$36k"),
        ("The quote is 18000 for the year.", "$18k"),
        ("We'll send an invoice for 12450 tomorrow.", "$12,450"),
        ("Hi Sam, the renewal is 48000 for next year.", "$48k"),
        ("Gross profit: 48000", "$48k"),
        ("Net income: 48000", "$48k"),
        ("Sales: 48000\nExpenses: 12000", "$12k"),
        ("Bookings this week: 48000", "$48k"),
        ("Amount due 12450.00 by Jan 15", "$12,450"),
        ("Pro plan: 9999/yr", "$9,999"),
        ("The team plan is 1500 per month.", "$1,500"),
        ("MRR now 15400 after the Globex upgrade", "$15,400"),
        ("the Globex deal is 48000, can you chase legal?", "$48k"),
        ("Their budget was 50000 last year.", "$50k"),
        ("They raised $48 million in October.", "$48M"),
        ("They raised $48 million in October.", "$48 million"),
    ],
)
def test_an_amount_as_mail_and_chat_write_it_vouches(source: str, figure: str) -> None:
    assert unwritten_dollars(f"Renewal worth {figure} is due", source) == []


@pytest.mark.parametrize(
    ("source", "invented"),
    [
        ("Globex has 1,200 seats on the old plan.", "$1,200"),
        ("Globex has 48k followers on LinkedIn.", "$48k"),
        ("Total: 1500 emails sent this week", "$1,500"),
        ("Invoice 1042 is attached.", "$1,042"),
        ("Expense report\nCost center: 4100\nApprover: Lee", "$4,100"),
        ("Remit payment to:\n4821 Commerce Dr, Dallas TX", "$4,821"),
        ("Budget: 1600 Amphitheatre Parkway", "$1,600"),
    ],
)
def test_a_count_or_a_document_number_is_not_money(source: str, invented: str) -> None:
    assert unwritten_dollars(f"Renewal worth {invented} is due", source) == [invented]


@pytest.mark.parametrize(
    "source",
    [
        "Price: 2026 edition",
        "Deal ID: 2000",
        "Amount of seats: 2000",
        '{"deal_id": 48213}',
        '{"year":2026}',
        '{"amount_minor": 48000}',
    ],
)
def test_a_label_for_something_else_is_not_money(source: str) -> None:
    figure = "$48k" if "48" in source else "$2k"

    assert unwritten_dollars(f"Renewal worth {figure} is due", source) == [figure]


@pytest.mark.parametrize(
    ("source", "invented", "figure"),
    [
        ("Active users: 12,000 as of this week. Budget: $9,000.", "$12k", "$9,000"),
        ("Globex seats: 48,000 across all regions. Price: 96,000.", "$48k", "$96k"),
        ("Employees: 4,800\nRevenue: 1,200,000", "$4,800", "$1.2M"),
        ("Followers: 48k\nDeal size: 30k", "$48k", "$30k"),
        ('Name,Employees,Revenue\nGlobex,"4,800","$1,200,000"', "$4,800", "$1.2M"),
        ("Name\tEmployees\tRevenue\nGlobex\t4,800\t1,200,000", "$4,800", "$1.2M"),
        ("| Name | Seats | Price |\n|---|---|---|\n| Globex | 4,800 | 12,000 |", "$4,800", "$12k"),
    ],
)
def test_a_counts_grouped_number_is_not_money(source: str, invented: str, figure: str) -> None:
    assert unwritten_dollars(f"Globex is worth {invented}", source) == [invented]
    assert unwritten_dollars(f"Globex is worth {figure}", source) == []


@pytest.mark.parametrize(
    "source",
    [
        "We can renew at €48,000 per year.",
        "We can renew at € 48k per year.",
        "We can renew at 48,000 EUR per year.",
        "Renewal: EUR 48000",
        "Renewal at £48k.",
        "Renewal at 48,000 pounds.",
        "Renewal at CA$48,000.",
        "Renewal at A$ 48,000.",
        "Price: ¥48,000",
        json.dumps({"deal": {"amount": 48000, "currency": "EUR"}}),
        json.dumps({"deal": {"amount": "48000", "currency": "EUR"}}),
        json.dumps({"Amount": 48000, "CurrencyIsoCode": "GBP"}, indent=1),
    ],
)
def test_an_amount_in_another_currency_never_vouches_for_dollars(source: str) -> None:
    assert unwritten_dollars("A $48k renewal", source) == ["$48k"]
    assert unwritten_dollars("A $48k renewal", f"{source}\nGlobex: US$48,000") == []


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
    ],
)
def test_an_amount_in_a_connectors_own_json_shape_vouches(result: str, figure: str) -> None:
    assert unwritten_dollars(f"Globex is worth {figure}", result) == []


@pytest.mark.parametrize(
    ("result", "invented"),
    [
        (_notion("Employees", {"type": "number", "number": 4800}), "$4,800"),
        (json.dumps({"total": 1250, "results": []}), "$1,250"),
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


@pytest.mark.parametrize(
    ("heading", "source"),
    [
        ("Close the $48k add-on", "amount 48000usd"),
        ("Close the $48k add-on", "amount 48000USD"),
        ("Pay $9 now", "amount 9usd"),
        ("Pay $9 now", "amount 9 Dollars"),
        ("Pay $1,299 now", "total $1,299.00"),
    ],
)
def test_a_figure_named_in_dollars_vouches_in_any_case(heading: str, source: str) -> None:
    assert checked(heading, source) == heading


@pytest.mark.parametrize(
    "written",
    [
        "Email priya@acme.com about the pilot",
        "Open https://acme.com/pilot",
        "Atlas drafted a reply to Priya",
        "Pending reply to Priya",
        "Approval needed for the Priya email",
        "",
        "   ",
        None,
        42,
    ],
)
def test_what_cant_be_tidied_is_refused(written: object) -> None:
    assert checked(written, CHAT) is None


@pytest.mark.parametrize(
    "written",
    [
        "Reply to Priya to lock in the $30,000 pilot",
        "Reply to Priya to lock in the $30k pilot",
        "Renew Globex at $12.5k",
        "Renew Globex at $12,500",
        "Renew Globex at $13k",
    ],
)
def test_a_dollar_figure_written_in_the_chat_is_kept(written: str) -> None:
    assert checked(written, CHAT) == written


@pytest.mark.parametrize(
    "written",
    [
        "Reply to Priya to lock in the $50k pilot",
        "Reply to Priya to lock in the $3k pilot",
        "Renew Globex at $14k",
        "Close the $1.2M Acme deal",
    ],
)
def test_a_dollar_figure_written_nowhere_refuses_the_heading(written: str) -> None:
    assert checked(written, CHAT) is None


def test_a_cards_numbers_never_vouch_for_a_dollar_figure() -> None:
    payload = {
        "amount": {"amount_minor": 129900, "display": "$1,299.00", "currency": "USD"},
        "pay_with": 42,
        "balance": 1200,
    }
    source = source_of("Buy the SaaStr pass", payload, "")

    assert checked("Buy the $1,299 SaaStr pass", source) == "Buy the $1,299 SaaStr pass"
    for invented in ("$129,900", "$130k", "$42", "$1,200"):
        assert checked(f"Buy the {invented} SaaStr pass", source) is None, invented


def test_a_dollar_figure_on_money_in_another_currency_is_refused() -> None:
    payload = {"amount": {"display": "€1,299.00", "currency": "EUR"}}
    source = source_of("Buy the pass", payload, "")

    assert other_money(payload)
    assert checked("Buy the $1,299 pass", source, other_currency=True) is None
    assert checked("Buy the SaaStr pass", source, other_currency=True) == "Buy the SaaStr pass"
