"""The finance connections a run may use: every connection whose provider does finance work and
which the profile hasn't switched off (`config.finance_switched_on`)."""

from atlas.config import finance_switched_on
from atlas.connections.reach import Reach, Using, reachable


def finance_reaches(using: Using) -> list[Reach]:
    """Every finance connection the profile hasn't switched off, in the order the rep made them."""
    return [
        reach
        for reach in reachable(using, "finance")
        if finance_switched_on(reach.connection.provider)
    ]
