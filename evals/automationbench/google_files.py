"""Google Sheets and Drive between Atlas and AutomationBench: its answers already have Google's
shape, so only refusals get their HTTP status, a range naming a whole sheet gets the cells part
AutomationBench needs when a spreadsheet has more than one sheet, and Drive `files.list` queries
are evaluated against real Drive query syntax."""

import re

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
        ranges = sent.params.get("ranges")
        if ranges is None:
            return sent
        whole = [ranges] if isinstance(ranges, str) else list(ranges)
        cells = [r if "!" in r else f"{r}!A:ZZ" for r in whole]
        return Asked(sent.method, sent.url, {**sent.params, "ranges": cells}, sent.body)

    async def answer(self, request: httpx.Request, fetch: Fetch) -> httpx.Response:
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


def _is_drive_list(request: httpx.Request) -> bool:
    return request.method == "GET" and request.url.path in {"/drive/v3/files", "/drive/v2/files"}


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
