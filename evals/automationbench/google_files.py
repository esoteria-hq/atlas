"""Google Sheets and Drive between Atlas and AutomationBench: its answers already have Google's
shape, so only refusals get their HTTP status, and a range naming a whole sheet gets the cells
part AutomationBench needs when a spreadsheet has more than one sheet."""

import httpx

from evals.automationbench.calls import Fetch, answer, asked_as_sent, json_object, one_call, parsed
from evals.automationbench.world import Asked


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
        return answer(request, 200, found)
