"""`atlas cloud-computer challenges`: an admin's reading of the profile's cloud computer's
challenge counts by day, site, kind and route, newest day first, with how many Atlas attempted,
passed and handed over, so whether the Mac route clears blocks the Cloud route meets, and how
often Atlas gets past a captcha itself, rest on data. Run for a profile as
`profilectl challenges <name>`."""

from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_challenges import challenge_counts

_HEADINGS = ("day", "site", "kind", "route", "count", "attempted", "passed", "handed over")


async def print_challenges(computer: CloudComputer | None) -> None:
    """Print the counts as a table, or one plain line when there is no cloud computer, it is
    asleep (never woken for this), it doesn't answer, or nothing has been counted."""
    if computer is None:
        print("This profile has no cloud computer.")
        return
    try:
        counts = await challenge_counts(computer)
    except CloudComputerError as unread:
        print(unread)
        return
    finally:
        await computer.aclose()
    if not counts:
        print("No challenges counted yet.")
        return
    counts.sort(key=lambda c: (c.site, c.kind, c.route))
    counts.sort(key=lambda c: c.day, reverse=True)
    rows = [
        _HEADINGS,
        *(
            (c.day, c.site, c.kind, c.route)
            + tuple(str(n) for n in (c.count, c.attempted, c.passed, c.handed_over))
            for c in counts
        ),
    ]
    widths = [max(len(row[column]) for row in rows) for column in range(len(_HEADINGS) - 1)]
    for row in rows:
        padded = (cell.ljust(width) for cell, width in zip(row[:-1], widths, strict=True))
        print("  ".join([*padded, row[-1]]))
