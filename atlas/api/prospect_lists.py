"""The prospect lists Atlas fills, read for Sales' list view. Atlas is filling a column while a
spend the user approved on it is under way (an Apollo email lookup fills `email`, a Clay research
`signal`); Atlas's own lookups run inside a chat's tool call, which leaves no mark to read, so a
column they fill is never said to be filling. Nothing here writes."""

from atlas.api.contracts.prospect_lists import (
    ProspectColumnKind,
    ProspectColumnView,
    ProspectListListParams,
    ProspectListListResult,
    ProspectListRowsParams,
    ProspectListRowsResult,
    ProspectListView,
    ProspectRowView,
    ProspectSignalView,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.routines import Connection
from atlas.api.rpc_errors import RpcError
from atlas.store import prospects
from atlas.store.list_spends import list_spends
from atlas.store.prospects import Fill, SheetColumn, SheetRow

# The sheet's columns in order, each with its kind; one marked always is listed even empty, the
# rest only once they hold something, Atlas is filling them or a card waits to fill them.
_COLUMNS: tuple[tuple[SheetColumn, ProspectColumnKind, bool], ...] = (
    ("name", "given", True),
    ("title", "given", False),
    ("company", "given", False),
    ("place", "given", False),
    ("email", "filled", True),
    ("phone", "filled", False),
    ("signal", "signal", False),
)

# The column each spend's work fills.
_FILLS: dict[str, SheetColumn] = {
    "apollo.emails": "email",
    "clay.research": "signal",
    "prospects.waterfall": "email",
}

_EMPTY = Fill(0, {})


async def listing(connection: Connection, _: ProspectListListParams) -> ProspectListListResult:
    database = connection.database
    fills = prospects.fills(database)
    spends = list_spends(database)
    views: list[ProspectListView] = []
    for listed in prospects.prospect_lists(database):
        mine = [spend for spend in spends if spend.list_id == listed.id]
        filling = {_FILLS.get(s.work) for s in mine if s.status == "sending"}
        asked = {_FILLS.get(s.work) for s in mine if s.status == "pending"}
        fill = fills.get(listed.id, _EMPTY)
        views.append(
            ProspectListView(
                id=listed.id,
                name=listed.name,
                created_at=listed.created_at,
                rows=fill.kept,
                columns=[
                    ProspectColumnView(
                        id=column,
                        kind=kind,
                        filled=fill.filled.get(column, 0),
                        total=fill.kept,
                        filling=column in filling,
                    )
                    for column, kind, always in _COLUMNS
                    if always
                    or fill.filled.get(column, 0) > 0
                    or column in filling
                    or column in asked
                ],
                waiting_card_ids=[s.card_id for s in mine if s.status == "pending"],
            )
        )
    return ProspectListListResult(lists=views)


async def rows(connection: Connection, params: ProspectListRowsParams) -> ProspectListRowsResult:
    database = connection.database
    if prospects.list_by_id(database, params.list_id) is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That list doesn't exist.")
    found, total = prospects.sheet_rows(
        database, params.list_id, offset=params.offset, limit=params.limit
    )
    return ProspectListRowsResult(rows=[_row(one) for one in found], total=total)


def _row(sheet_row: SheetRow) -> ProspectRowView:
    row, person, research = sheet_row.row, sheet_row.row.prospect, sheet_row.row.research
    return ProspectRowView(
        row=row.row,
        name=person.name,
        title=person.title,
        company=person.company,
        place=person.place,
        email=person.email,
        phone=person.phone,
        signal=None
        if research is None
        else ProspectSignalView(
            question=research.question,
            answer=research.answer,
            why=research.why,
            at=sheet_row.researched_at,
        ),
    )


PROSPECT_LIST_ANSWERS = (
    rpc(
        "prospect_list.list",
        listing,
        (
            "Read every prospect list, newest first: each column's filled and total kept rows,"
            " whether Atlas is filling it now, and the cards waiting on the user's yes to fill"
            " one."
        ),
    ),
    rpc(
        "prospect_list.rows",
        rows,
        (
            "Read a page of a prospect list's kept rows in list order, each with its signal and"
            " its age."
        ),
    ),
)
