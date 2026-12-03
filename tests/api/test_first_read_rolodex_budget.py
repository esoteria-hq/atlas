"""A full Rolodex's first page stays within its budget."""

from tests.api import heavy_profile as seed
from tests.api.first_read_budget import KB, sent
from tests.api.rpc import Rpc


def test_a_full_rolodex_stays_within_budget(rpc: Rpc) -> None:
    seed.rolodex(people=2_000, companies=300)

    # What the Rolodex opens on: Everyone's first rows, every tab's count and Within reach's four.
    answer = rpc.call("rolodex.pages", {"tab": "all", "limit": 50, "reach": 4})

    assert sent(answer) < 29 * KB
    assert len(answer["pages"]) == 50
    assert answer["more"] is True
