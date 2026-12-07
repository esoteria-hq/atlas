"""Read-only methods for the prospect lists Atlas fills, as Sales' list view shows them."""

from atlas.api.contracts.prospect_lists import (
    ProspectListListParams,
    ProspectListListResult,
    ProspectListRowsParams,
    ProspectListRowsResult,
)
from atlas.api.contracts.registry_types import MethodContract

PROSPECT_LIST_LIST = MethodContract(
    "prospect_list.list",
    ProspectListListParams,
    ProspectListListResult,
    "Read every prospect list, newest first: each column's filled and total kept rows, whether"
    " Atlas is filling it now, and the cards waiting on the user's yes to fill one.",
)
PROSPECT_LIST_ROWS = MethodContract(
    "prospect_list.rows",
    ProspectListRowsParams,
    ProspectListRowsResult,
    "Read a page of a prospect list's kept rows in list order, each with its signal and its age.",
)

PROSPECT_LIST_METHODS = (
    PROSPECT_LIST_LIST,
    PROSPECT_LIST_ROWS,
)
