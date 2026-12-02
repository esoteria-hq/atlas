"""The user's Rolodex in the evals that read it: three companies, each with its people, its open
deal and a sign of risk, so an account review takes a read of every page."""

from atlas.store.rolodex_pages import Change


def _person(name: str, title: str, company: str, note: str) -> Change:
    slug = "-".join(name.lower().split())
    return Change(
        f"people/{slug}.md",
        f"---\nkind: person\nname: {name}\ntitle: {title}\ncompany: companies/{company}\n"
        f"relationship: client\nupdated: 2026-10-23\n---\n\n# {name}\n\n{note}\n\n"
        "Uncertainties: none\n",
    )


def _company(name: str, deal: str, note: str) -> Change:
    slug = name.lower()
    return Change(
        f"companies/{slug}.md",
        f"---\nkind: company\nname: {name}\ndomains: [{slug}.com]\ndeals:\n  - {deal}\n"
        f"updated: 2026-10-23\n---\n\n# {name}\n\n{note}\n\nUncertainties: none\n",
    )


PAGES = [
    _person("Priya Rao", "VP Operations", "acme", "Asked for a volume discount past 50 seats."),
    _person("Dan Okafor", "IT lead", "acme", "Runs the rollout; trialing a competitor."),
    _company(
        "Acme",
        "{name: Acme renewal, stage: negotiating, amount: 48000, currency: USD,"
        " close: 2026-11-15, people: [people/priya-rao, people/dan-okafor]}",
        "Renewal is on the line: their IT lead is trialing a competitor.",
    ),
    _person("Sam Lee", "Head of Sales Ops", "globex", "Wants a pricing call with their CFO."),
    _company(
        "Globex",
        "{name: Globex expansion, stage: meeting, amount: 120000, currency: USD,"
        " close: 2026-12-01, people: [people/sam-lee]}",
        "Proposal sent; the CFO has not seen it yet.",
    ),
    _person("Maria Lopez", "Director of Finance", "contoso", "Our champion; left Contoso in Oct."),
    _company(
        "Contoso",
        "{name: Contoso pilot, stage: replied, amount: 25000, currency: USD,"
        " close: 2026-10-01, people: [people/maria-lopez]}",
        "No reply since our champion left; the close date has passed.",
    ),
]


def fill() -> None:
    """Write the pages into the profile's Rolodex (imported here, as the profile is the case's)."""
    from atlas.store.rolodex_pages import write

    write(PAGES, by="atlas", why="eval case")
