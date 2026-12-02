"""The Link the sample world's Link purchase waits in, under `up --fixture productivity`: the
user's Link account, the sign-in `seed-world.py` stores for it and the spend request its purchase
card names. The fixture's scripted Link (the tests' `FakeLink`) knows all three from each start
(`stand_in`), as the real Link keeps them across the engine's restarts, so the engine's
`link.purchases` job follows the seeded card as it follows one RequestCardPurchase made.
"""

from typing import TYPE_CHECKING

from atlas.integrations.link import SCOPES
from atlas.integrations.tokens import Tokens

if TYPE_CHECKING:
    from tests.fakes.fake_link import FakeLink

ADDRESS = "dana@northwind.io"
NAME = "Dana Reyes"
CARD_ID = "csmrpd_seeded_visa"
SPEND_REQUEST = "lsrq_seeded"
TOKENS = Tokens(
    "liwltoken_seeded", "liwlrefresh_seeded", expires_at=4_102_444_800.0, scopes=SCOPES
)


def stand_in(link: "FakeLink") -> None:
    """Teach the scripted Link the seeded user, their sign-in and their waiting spend request."""
    from tests.fakes.fake_link import LinkCard, LinkUser

    user = LinkUser(
        "lnkusr_seeded",
        ADDRESS,
        NAME,
        cards=(LinkCard(CARD_ID, "visa", "4242", nickname="Work Visa", is_default=True),),
    )
    link.add_user(user)
    link.signed_in(user, TOKENS)
    link.holds(
        SPEND_REQUEST,
        user,
        {"amount": 39900, "currency": "usd", "payment_details": CARD_ID, "test": False},
    )
