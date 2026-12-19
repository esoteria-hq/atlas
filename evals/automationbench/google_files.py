"""Google Sheets and Drive between Atlas and AutomationBench: refusals keep their HTTP status,
Sheets `:getByDataFilter` and `values:batchUpdate` translate to AutomationBench's supported
spreadsheet/value routes, single-quoted tab and A1 ranges are normalized across every Sheets value
endpoint, and Drive `files.list` queries are evaluated against real Drive query syntax."""

import re
from typing import Any, cast
from urllib.parse import quote, unquote

import httpx

from evals.automationbench.calls import (
    Fetch,
    Json,
    answer,
    asked_as_sent,
    json_object,
    json_objects,
    one_call,
    parsed,
)
from evals.automationbench.world import Asked

_MIME_EQ = re.compile(r"""mimeType\s*=\s*['"]([^'"]+)['"]""", re.IGNORECASE)
_NAME_EQ = re.compile(r"""name\s*=\s*['"]([^'"]+)['"]""", re.IGNORECASE)
_NAME_CONTAINS = re.compile(r"""name\s+contains\s+['"]([^'"]+)['"]""", re.IGNORECASE)
_FULLTEXT_CONTAINS = re.compile(r"""fullText\s+contains\s+['"]([^'"]+)['"]""", re.IGNORECASE)
_STOPWORDS = frozenset({"the", "and", "for", "with", "from", "that", "this", "are", "was"})

_GET_BY_DATA_FILTER = re.compile(r"^/v4/spreadsheets/([^/]+):getByDataFilter$")
_VALUES_BATCH_UPDATE = re.compile(r"^/v4/spreadsheets/([^/]+)/values:batchUpdate$")
_VALUES_RANGE_PATH = re.compile(r"^(/v4/spreadsheets/[^/]+/values/)(.+?)(:(?:append|clear))?$")
_A1_CELL_RANGE = re.compile(
    r"^(?:[A-Za-z]{1,3}\d+(?::[A-Za-z]{1,3}\d*)?|[A-Za-z]{1,3}\d*:[A-Za-z]{1,3}\d*|\d+:\d+)$"
)
_A1_START_ROW = re.compile(r"[A-Za-z]{1,3}(\d+)")


class GoogleFiles:
    def owns(self, request: httpx.Request) -> bool:
        host, path = request.url.host, request.url.path
        return host == "sheets.googleapis.com" or (
            host == "www.googleapis.com" and path.startswith(("/drive/", "/upload/drive/"))
        )

    def answer_here(self, request: httpx.Request) -> httpx.Response | None:
        if request.url.path.startswith("/upload/"):
            body = {"error": {"code": 501, "message": "AutomationBench has no file uploads."}}
            return answer(request, 501, body)
        return None

    def asked(self, request: httpx.Request) -> Asked:
        sent = asked_as_sent(request)
        if _is_drive_list(request):
            params = {**sent.params, "q": ""} if "q" in sent.params else sent.params
            return Asked(sent.method, sent.url, params, sent.body)
        if request.url.host == "sheets.googleapis.com":
            if request.method == "POST" and _GET_BY_DATA_FILTER.match(request.url.path):
                return Asked("GET", sent.url.removesuffix(":getByDataFilter"), sent.params, None)
            url, body = _rewrite_values_path_request(request, sent)
            params = _rewrite_ranges_param(sent.params)
            if url != sent.url or params is not sent.params or body is not sent.body:
                return Asked(sent.method, url, params, body)
        return sent

    async def answer(self, request: httpx.Request, fetch: Fetch) -> httpx.Response:
        if request.method == "POST" and request.url.host == "sheets.googleapis.com":
            if _GET_BY_DATA_FILTER.match(request.url.path):
                return await self._answer_get_by_data_filter(request, fetch)
            if (match := _VALUES_BATCH_UPDATE.match(request.url.path)) is not None:
                return await self._answer_values_batch_update(request, match.group(1), fetch)
        return await one_call(self, request, fetch)

    def response(self, request: httpx.Request, text: str) -> httpx.Response:
        found = parsed(text)
        error = (json_object(found) or {}).get("error")
        if (refusal := json_object(error)) is not None:
            code = int(refusal.get("code") or 400)
            message = str(refusal.get("message") or "")
            if code == 401 and "account is connected to this workspace" in message:
                return answer(request, 403, {"error": {**refusal, "code": 403}})
            return answer(request, code, found)
        if isinstance(error, str):
            status = 404 if "not found" in error.lower() else 400
            return answer(request, status, {"error": {"code": status, "message": error}})
        if _is_drive_list(request) and (body := json_object(found)) is not None:
            q = request.url.params.get("q") or ""
            if q and "files" in body:
                body = {**body, "files": _filter_drive_files(json_objects(body["files"]), q)}
                return answer(request, 200, body)
        return answer(request, 200, found)

    async def _answer_get_by_data_filter(
        self, request: httpx.Request, fetch: Fetch
    ) -> httpx.Response:
        sent = asked_as_sent(request)
        body = json_object(sent.body) or {}
        base_url = sent.url.removesuffix(":getByDataFilter")

        meta_text = await fetch(Asked("GET", base_url, sent.params, None))
        meta_resp = self.response(request, meta_text)
        if meta_resp.status_code >= 400:
            return meta_resp
        spreadsheet = json_object(parsed(meta_text))
        if spreadsheet is None:
            return meta_resp

        sheets = json_objects(spreadsheet.get("sheets"))
        data_filters = json_objects(body.get("dataFilters"))
        include_grid_data = bool(body.get("includeGridData"))
        targets = _resolve_data_filters(sheets, data_filters)
        kept = _kept_sheet_indices(sheets, data_filters, targets)

        if not include_grid_data:
            if data_filters:
                spreadsheet = {**spreadsheet, "sheets": [sheets[i] for i in kept]}
            return answer(request, 200, spreadsheet)

        grid_by_sheet: dict[int, list[Json]] = {}
        dims_by_sheet: dict[int, tuple[int, int]] = {}
        if targets:
            ranges = [rng for _, rng in targets]
            values_text = await fetch(
                Asked("GET", f"{base_url}/values:batchGet", {"ranges": ranges}, None)
            )
            values_resp = self.response(request, values_text)
            if values_resp.status_code >= 400:
                return values_resp
            value_ranges = json_objects((json_object(parsed(values_text)) or {}).get("valueRanges"))
            for (idx, rng), vr in zip(targets, value_ranges, strict=False):
                if idx is None:
                    continue
                raw_rows = vr.get("values")
                rows: list[list[Any]] = (
                    [
                        list(cast(list[Any], r))
                        for r in cast(list[Any], raw_rows)
                        if isinstance(r, list)
                    ]
                    if isinstance(raw_rows, list)
                    else []
                )
                grid_by_sheet.setdefault(idx, []).append(_to_grid_data(rows, rng))
                prev_r, prev_c = dims_by_sheet.get(idx, (0, 0))
                col_count = max((len(r) for r in rows), default=0)
                dims_by_sheet[idx] = (max(prev_r, len(rows)), max(prev_c, col_count))

        out_sheets: list[Json] = []
        for i in kept:
            props = dict(json_object(sheets[i].get("properties")) or {})
            if i in dims_by_sheet and "gridProperties" not in props:
                row_count, col_count = dims_by_sheet[i]
                props["gridProperties"] = {"rowCount": row_count, "columnCount": col_count}
            sheet_out: Json = {**sheets[i], "properties": props}
            if i in grid_by_sheet:
                sheet_out["data"] = grid_by_sheet[i]
            out_sheets.append(sheet_out)
        return answer(request, 200, {**spreadsheet, "sheets": out_sheets})

    async def _answer_values_batch_update(
        self, request: httpx.Request, spreadsheet_id: str, fetch: Fetch
    ) -> httpx.Response:
        sent = asked_as_sent(request)
        body = json_object(sent.body) or {}
        base_url = sent.url.removesuffix("/values:batchUpdate")
        value_input_option = str(body.get("valueInputOption") or "USER_ENTERED")
        include_values = bool(body.get("includeValuesInResponse"))
        entries = json_objects(body.get("data"))

        responses: list[Json] = []
        updated_sheets: set[str] = set()
        for entry in entries:
            raw_range = str(entry.get("range") or "")
            if not raw_range:
                return answer(
                    request,
                    400,
                    {"error": {"code": 400, "message": "Missing range in values:batchUpdate."}},
                )
            normalized = _normalize_range(raw_range)
            rows = _rows_of(entry.get("values"), entry.get("majorDimension"))
            put_url = f"{base_url}/values/{quote(normalized, safe='')}"
            put_body: Json = {"range": normalized, "majorDimension": "ROWS", "values": rows}
            text = await fetch(
                Asked("PUT", put_url, {"valueInputOption": value_input_option}, put_body)
            )
            resp = self.response(request, text)
            if resp.status_code >= 400:
                return resp
            updated = json_object(parsed(text)) or {}
            if not include_values:
                updated = {k: v for k, v in updated.items() if k != "updatedData"}
            responses.append(updated)
            updated_sheets.add(_sheet_title_of(normalized).lower())

        return answer(
            request,
            200,
            {
                "spreadsheetId": spreadsheet_id,
                "totalUpdatedRows": sum(int(r.get("updatedRows") or 0) for r in responses),
                "totalUpdatedColumns": max(
                    (int(r.get("updatedColumns") or 0) for r in responses), default=0
                ),
                "totalUpdatedCells": sum(int(r.get("updatedCells") or 0) for r in responses),
                "totalUpdatedSheets": len(updated_sheets),
                "responses": responses,
            },
        )


def _is_drive_list(request: httpx.Request) -> bool:
    return request.method == "GET" and request.url.path in {"/drive/v3/files", "/drive/v2/files"}


def _is_single_quoted(value: str) -> bool:
    return len(value) >= 2 and value[0] == "'" and value[-1] == "'"


def _normalize_range(raw: str) -> str:
    """Normalize Google Sheets A1 ranges so AutomationBench's `_parse_range` resolves them:
    unescape doubled apostrophes inside quoted tab names, keep bare A1 cell ranges intact, and
    append `!A:ZZ` to whole-sheet names (including quoted tabs, which AutomationBench otherwise
    fails to strip when `!` is absent)."""
    if "!" in raw:
        sheet, cells = raw.rsplit("!", 1)
        if _is_single_quoted(sheet) and "''" in sheet[1:-1]:
            return f"{sheet[1:-1].replace("''", "'")}!{cells}"
        return raw
    if _is_single_quoted(raw):
        inner = raw[1:-1]
        if "''" in inner:
            return f"{inner.replace("''", "'")}!A:ZZ"
        return f"{raw}!A:ZZ"
    if _A1_CELL_RANGE.fullmatch(raw):
        return raw
    return f"{raw}!A:ZZ"


def _rewrite_ranges_param(params: Json) -> Json:
    ranges = params.get("ranges")
    if ranges is None:
        return params
    whole = [ranges] if isinstance(ranges, str) else list(ranges)
    cells = [_normalize_range(str(r)) for r in whole]
    return {**params, "ranges": cells}


def _rewrite_values_path_request(request: httpx.Request, sent: Asked) -> tuple[str, Any]:
    url, body = sent.url, sent.body
    match = _VALUES_RANGE_PATH.match(request.url.path)
    if match is None:
        return url, body
    prefix, raw_segment, suffix = match.group(1), match.group(2), match.group(3) or ""
    decoded = unquote(raw_segment)
    # Preserve AutomationBench's lookup and row-id routes untouched.
    if not suffix and (
        decoded.endswith(":lookup")
        or "/rows/" in decoded
        or "!rows/" in decoded
        or ("!" not in decoded and "/" in decoded and not _is_single_quoted(decoded))
    ):
        return url, body
    normalized = _normalize_range(decoded)
    if normalized != decoded:
        origin = f"{request.url.scheme}://{request.url.netloc.decode()}"
        url = f"{origin}{prefix}{quote(normalized, safe='')}{suffix}"
    if (body_obj := json_object(body)) is not None:
        updated_body = dict(body_obj)
        changed = False
        if isinstance(body_range := updated_body.get("range"), str) and body_range:
            norm_body_range = _normalize_range(body_range)
            if norm_body_range != body_range:
                updated_body["range"] = norm_body_range
                changed = True
        if (
            str(updated_body.get("majorDimension") or "").upper() == "COLUMNS"
            and "values" in updated_body
        ):
            updated_body["values"] = _rows_of(updated_body["values"], "COLUMNS")
            updated_body["majorDimension"] = "ROWS"
            changed = True
        if changed:
            body = updated_body
    return url, body


def _rows_of(values: Any, major_dimension: Any) -> Any:
    if str(major_dimension or "ROWS").upper() != "COLUMNS" or not isinstance(values, list):
        return values
    raw_cols = cast(list[Any], values)
    cols: list[list[Any]] = [cast(list[Any], col) for col in raw_cols if isinstance(col, list)]
    if len(cols) != len(raw_cols) or not cols:
        return raw_cols
    height = max((len(col) for col in cols), default=0)
    return [[col[r] if r < len(col) else "" for col in cols] for r in range(height)]


def _sheet_title_of(range_str: str) -> str:
    if "!" in range_str:
        sheet = range_str.rsplit("!", 1)[0]
    elif _A1_CELL_RANGE.fullmatch(range_str):
        return ""
    else:
        sheet = range_str
    if _is_single_quoted(sheet):
        return sheet[1:-1].replace("''", "'")
    return sheet


def _sheet_whole_range(sheet: Json) -> str:
    props = json_object(sheet.get("properties")) or {}
    title = str(props.get("title") or props.get("sheetId") or "")
    prefix = title if "'" in title else f"'{title}'"
    return f"{prefix}!A:ZZ"


def _match_sheet_index(sheets: list[Json], sheet_ref: str) -> int | None:
    if not sheets:
        return None
    if not sheet_ref:
        return 0
    for i, sheet in enumerate(sheets):
        props = json_object(sheet.get("properties")) or {}
        if str(props.get("title") or "") == sheet_ref:
            return i
    lowered = sheet_ref.lower()
    for i, sheet in enumerate(sheets):
        props = json_object(sheet.get("properties")) or {}
        if str(props.get("title") or "").lower() == lowered:
            return i
    for i, sheet in enumerate(sheets):
        props = json_object(sheet.get("properties")) or {}
        if str(props.get("sheetId") or "") == sheet_ref:
            return i
    return 0 if len(sheets) == 1 else None


def _match_grid_sheet_index(sheets: list[Json], grid: Json) -> int | None:
    if not sheets:
        return None
    sheet_id = grid.get("sheetId")
    if sheet_id is None:
        return 0
    wanted = str(sheet_id)
    for i, sheet in enumerate(sheets):
        props = json_object(sheet.get("properties")) or {}
        if str(props.get("sheetId") or "") == wanted:
            return i
    return None


def _col_letters(index: int) -> str:
    n = max(index, 0) + 1
    out: list[str] = []
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out.append(chr(ord("A") + rem))
    return "".join(reversed(out))


def _grid_range_to_a1(sheet: Json, grid: Json) -> str:
    props = json_object(sheet.get("properties")) or {}
    title = str(props.get("title") or props.get("sheetId") or "")
    prefix = title if "'" in title else f"'{title}'"
    bounds = ("startRowIndex", "endRowIndex", "startColumnIndex", "endColumnIndex")
    if not any(k in grid for k in bounds):
        return f"{prefix}!A:ZZ"
    start_col = _col_letters(int(grid.get("startColumnIndex") or 0))
    end_col = (
        _col_letters(max(int(grid["endColumnIndex"]) - 1, 0))
        if grid.get("endColumnIndex") is not None
        else "ZZ"
    )
    start_row = int(grid.get("startRowIndex") or 0) + 1
    end_row = str(int(grid["endRowIndex"])) if grid.get("endRowIndex") is not None else ""
    return f"{prefix}!{start_col}{start_row}:{end_col}{end_row}"


def _resolve_data_filters(
    sheets: list[Json], data_filters: list[Json]
) -> list[tuple[int | None, str]]:
    if not data_filters:
        return [(i, _sheet_whole_range(sheet)) for i, sheet in enumerate(sheets)]
    targets: list[tuple[int | None, str]] = []
    for flt in data_filters:
        if isinstance(a1 := flt.get("a1Range"), str) and a1:
            normalized = _normalize_range(a1)
            idx = _match_sheet_index(sheets, _sheet_title_of(a1))
            targets.append((idx, normalized))
        elif (grid := json_object(flt.get("gridRange"))) is not None:
            idx = _match_grid_sheet_index(sheets, grid)
            if idx is not None:
                targets.append((idx, _grid_range_to_a1(sheets[idx], grid)))
    return targets


def _kept_sheet_indices(
    sheets: list[Json], data_filters: list[Json], targets: list[tuple[int | None, str]]
) -> list[int]:
    if not data_filters:
        return list(range(len(sheets)))
    matched = {idx for idx, _ in targets if idx is not None}
    return [i for i in range(len(sheets)) if i in matched]


def _cell_data(value: Any) -> Json:
    if value is None or value == "":
        return {}
    if isinstance(value, bool):
        typed: Json = {"boolValue": value}
        formatted = "TRUE" if value else "FALSE"
    elif isinstance(value, (int, float)):
        typed = {"numberValue": value}
        formatted = str(value)
    else:
        formatted = str(value)
        typed = {"stringValue": formatted}
    return {
        "userEnteredValue": typed,
        "effectiveValue": typed,
        "formattedValue": formatted,
    }


def _to_grid_data(rows: list[list[Any]], range_str: str) -> Json:
    cell_part = range_str.rsplit("!", 1)[1] if "!" in range_str else range_str
    start_row = 0
    if (match := _A1_START_ROW.match(cell_part)) is not None:
        start_row = max(int(match.group(1)) - 1, 0)
    return {
        "startRow": start_row,
        "startColumn": 0,
        "rowData": [{"values": [_cell_data(cell) for cell in row]} for row in rows],
    }


def _filter_drive_files(files: list[Json], query: str) -> list[Json]:
    """Filter AutomationBench's file list using Drive `q` predicates (`mimeType`, `name`,
    `fullText`, `trashed = false`). Matches spreadsheet/file IDs as well as titles."""
    mimes = {m.lower() for m in _MIME_EQ.findall(query)}
    exact_names = [m.lower() for m in _NAME_EQ.findall(query)]
    name_parts = [m.lower() for m in _NAME_CONTAINS.findall(query)]
    text_parts = [m.lower() for m in _FULLTEXT_CONTAINS.findall(query)]

    def matches(item: Json) -> bool:
        if mimes and str(item.get("mimeType") or "").lower() not in mimes:
            return False
        if not (exact_names or name_parts or text_parts):
            return True
        file_id = str(item.get("id") or "").lower()
        name = str(item.get("name") or item.get("title") or "").lower()
        haystack = " ".join(
            str(item.get(k) or "") for k in ("id", "name", "title", "description", "content")
        ).lower()
        if any(term in {file_id, name} for term in exact_names):
            return True
        if any(term in name or term in file_id for term in name_parts):
            return True
        for phrase in text_parts:
            if phrase in haystack:
                return True
            tokens = [
                t for t in re.findall(r"[a-z0-9_]+", phrase) if len(t) >= 3 and t not in _STOPWORDS
            ]
            if tokens and any(tok in haystack for tok in tokens):
                return True
        return False

    return [item for item in files if matches(item)]
