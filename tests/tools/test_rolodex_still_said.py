"""The pages tied to a Rolodex change that still say a figure it replaced
(`tools/rolodex_still_said.py`), read from the top block as the page store reads it."""

from atlas.store.rolodex_pages import Change, write
from atlas.tools.rolodex_still_said import still_said


def test_a_deals_amount_written_as_the_page_store_reads_it_is_still_said_on_its_people() -> None:
    # Fix brief 2026-11-16 (item 2): `amount: 1e5` is 100,000 to the page store's check, but the
    # tool read it with yaml.safe_load as the words "1e5", so Priya's "100,000 USD" went unnamed.
    company = (
        "---\nkind: company\nname: Acme\ndeals:\n- name: Acme pilot\n  stage: negotiating\n"
        "  amount: 1e5\n  currency: USD\nupdated: 2026-11-03\n---\n\n# Acme\n\n"
        "Contact [[people/priya-shah]].\n\nUncertainties: none.\n"
    )
    priya = (
        "---\nkind: person\nname: Priya Shah\ncompany: companies/acme\nupdated: 2026-10-23\n"
        "---\n\n# Priya Shah\n\nOn the 100,000 USD Acme pilot.\n\nUncertainties: none.\n"
    )
    write(
        [Change("companies/acme.md", company), Change("people/priya-shah.md", priya)],
        by="atlas",
        why="reading",
    )

    after = company.replace("amount: 1e5", "amount: 50000")

    assert still_said({"companies/acme.md": company}, {"companies/acme.md": after}) == [
        {"path": "people/priya-shah.md", "words": ["100,000"]}
    ]
