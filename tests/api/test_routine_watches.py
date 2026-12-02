"""Every kind of source a schedule's contract lets it watch has its row in the one table of watch
kinds (how it is read, named and checked), and the routine tool offers the model each of them."""

from typing import get_args

from atlas.api.contracts.routines import RoutineWatch
from atlas.api.routine_watches import WATCH_KINDS
from atlas.tools.routines import TRIGGER_TYPES


def _contract_kinds() -> set[str]:
    (union, *_) = get_args(RoutineWatch.__value__)
    return {get_args(model.model_fields["kind"].annotation)[0] for model in get_args(union)}


def test_every_kind_a_schedule_may_watch_is_read_named_checked_and_offered() -> None:
    assert set(WATCH_KINDS) == _contract_kinds()
    assert set(TRIGGER_TYPES) == {"event", "github", *WATCH_KINDS}
