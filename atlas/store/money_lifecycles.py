"""The lifecycles of money: a card's money check. Declared as `atlas.store.lifecycles` declares
the rest, and listed in its `DECLARED`."""

from typing import Literal

from atlas.store.lifecycle import Lifecycle

type FinancialCardState = Literal[
    "pending", "retry", "researching", "assessed", "ignored", "stopped", "blocked"
]

type FinancialCardGroup = Literal["due"]

# A card's money check is queued pending when the card is made or changes (the `financial_*`
# triggers on approvals, execution_cards, proactive_observations, task_authority and card_worth;
# `financial.prepared_question`). Only a correction's writer goes through `move`: the rest match
# the row by its research session (`session_id`) or several rows at once, or write their own
# `WHERE`. A change queues it again only while it is followed (the `financial_followed` view
# leaves out stopped, ignored and blocked), from 202611041000; before that, from any state. Each
# move is here because a writer makes it:
FINANCIAL_CARDS = Lifecycle[FinancialCardState, FinancialCardGroup](
    table="financial_cards",
    column="state",
    key="card_key",
    moves={
        # Claimed for research (`financial.start`, fenced on the revision); set aside, an action
        # Home hasn't shown, or stopped with its work (`start`, blind); queued again by a change;
        # assessed by a correction of the outcome it shares (`financial_corrections`, through
        # `move` for each card of the outcome that holds an assessment).
        "pending": ("researching", "ignored", "stopped", "pending", "assessed"),
        "retry": ("researching", "ignored", "stopped", "pending", "assessed"),
        # Its findings recorded (`financial.submit`); failed, retried later or blocked after six
        # (`financial.fail`), or stopped with its work; queued again by a change, a profile that
        # changed under it (`check_profile`), a source that changed (`financial_evidence`) or
        # Forget everything (`financial_forget.forget_all`).
        "researching": ("assessed", "retry", "blocked", "stopped", "pending"),
        # Queued again by a change; a correction again.
        "assessed": ("pending", "assessed"),
        # Home showed the action (`financial.results_shown`); a correction, which counts as its
        # check, so showing it later researches nothing.
        "ignored": ("pending", "assessed"),
        # Never left: no change queues them again, and a correction gives them the figure without
        # moving them (`financial_corrections`).
        "stopped": (),
        "blocked": (),
    },
    groups={
        # Its research can start (`financial.due`, `start`).
        "due": ("pending", "retry"),
    },
    starts=("pending",),
    rests=("assessed", "ignored", "stopped", "blocked"),
    literals=("atlas.store.money_lifecycles.FinancialCardState",),
)
