"""The user's own Langfuse (v4), reached over its OpenTelemetry intake and public API: Traces sent
as OTLP JSON spans, traces deleted, scores written, dataset items saved.

Langfuse queues what it is sent, so a success says it took it, not that it is stored yet. A
deletion is carried out a few minutes later (Langfuse's `LANGFUSE_TRACE_DELETE_DELAY_MS`).
"""

import base64
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import httpx

from atlas.langfuse_config import LangfuseSettings

type Json = dict[str, Any]

# Langfuse reads spans as v4 at once only with this; without it they can arrive minutes later.
_INGESTION_VERSION = "4"
# Only an answer that the request is malformed means sending it again can't help; every other
# refusal (keys, a wrong address, too large, a timeout, too busy) waits and is tried again.
_REFUSED_ON = frozenset({400, 422})
# Langfuse deletes at most this many traces per request.
_DELETE_AT_MOST = 1000

# Whether Langfuse may have taken a request that failed. Langfuse files a span sent twice as two,
# so an export it may have taken is never sent again; where it can't be told, it may have.
#
#   certainly not taken                          | may have been taken
#   ---------------------------------------------+----------------------------------------------
#   ConnectError, ConnectTimeout: no connection  | ReadTimeout, ReadError: sent, answer lost
#   PoolTimeout: never left the client's pool    | WriteTimeout, WriteError: cut off while
#   ProxyError: the proxy never connected on     |   sending, some or all of it out
#   UnsupportedProtocol: the address can't be    | CloseError: out, then the connection broke
#     sent to                                    | RemoteProtocolError: the answer was broken
#   4xx: Langfuse (or what is in front of it)    | LocalProtocolError: the client broke off mid-
#     answered that it didn't take it (a 429     |   request, maybe after its headers went
#     and a 408 too)                             | 500, 502, 504: failed or cut off after it may
#   503: unavailable, not taking anything        |   have queued it
#   301, 302, 307, 308: the address moved; what  | 303 and any other 3xx: may answer after it
#     answered never handled it                  |   handled it
#   2xx not JSON: something else answers at the  | any other 5xx, any other httpx error
#     address (Langfuse always answers JSON), so |
#     the copies wait for the address to be put  |
#     right rather than be given up on           |
_NOT_TAKEN_ERRORS: tuple[type[httpx.HTTPError], ...] = (
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.PoolTimeout,
    httpx.ProxyError,
    httpx.UnsupportedProtocol,
)
_NOT_TAKEN_REDIRECTS = frozenset({301, 302, 307, 308})


def _uncertain_status(status: int) -> bool:
    if 400 <= status < 500 or status == 503:
        return False
    return status not in _NOT_TAKEN_REDIRECTS


class LangfuseUnavailable(Exception):
    """Langfuse didn't take it: unreachable, busy or failing (5xx), or it refused (4xx), said.
    `refused`: it answered that this request is malformed (400, 422), so sending it again as it
    is won't help. `uncertain`: it may have taken it all the same (the request went out and its
    answer was lost or broken), so sending it again may file it twice."""

    def __init__(
        self, message: str, *, status: int | None = None, uncertain: bool | None = None
    ) -> None:
        super().__init__(message)
        self.refused = status in _REFUSED_ON
        self.uncertain = (
            uncertain if uncertain is not None else status is not None and _uncertain_status(status)
        )


class Langfuse:
    """One profile's client of Langfuse, on `http` (whose own timeouts apply)."""

    def __init__(self, settings: LangfuseSettings, http: httpx.AsyncClient) -> None:
        self._address = settings.address
        self._http = http
        pair = f"{settings.public_key}:{settings.secret_key}".encode()
        self._headers = {"Authorization": f"Basic {base64.b64encode(pair).decode()}"}

    async def send_spans(self, spans: Json) -> None:
        """Send an OTLP JSON export (`resourceSpans`). Raises LangfuseUnavailable."""
        await self._request(
            "POST",
            "/api/public/otel/v1/traces",
            json=spans,
            headers={"x-langfuse-ingestion-version": _INGESTION_VERSION},
        )

    async def delete_traces(self, trace_ids: Sequence[str]) -> None:
        """Ask Langfuse to delete these traces (it does so a few minutes later)."""
        for start in range(0, len(trace_ids), _DELETE_AT_MOST):
            batch = list(trace_ids[start : start + _DELETE_AT_MOST])
            await self._request("DELETE", "/api/public/traces", json={"traceIds": batch})

    async def score(self, score: Json) -> None:
        """Write a score (`POST /api/public/scores`); sent again with the same id and timestamp,
        it replaces the one before."""
        await self._request("POST", "/api/public/scores", json=score)

    async def delete_score(self, score_id: str) -> None:
        """Delete a score; one that isn't there is gone already."""
        await self._request("DELETE", f"/api/public/scores/{score_id}", missing_ok=True)

    async def save_dataset_item(self, item: Json) -> None:
        """Save a dataset item (upserted on its `id`), the dataset made first if it is new."""
        name = item["datasetName"]
        if await self._request("GET", _dataset_path(name), missing_ok=True) is None:
            await self._request("POST", "/api/public/v2/datasets", json={"name": name})
        await self._request("POST", "/api/public/dataset-items", json=item)

    async def dataset(self, name: str) -> Json | None:
        """The dataset of that name (its `id` among the rest), or None when there is none."""
        found: Json | None = await self._request("GET", _dataset_path(name), missing_ok=True)
        return found

    async def dataset_items(self, dataset: str) -> list[Json]:
        """Every item of a dataset."""
        items: list[Json] = []
        page = 1
        while True:
            answer = await self._request(
                "GET",
                "/api/public/dataset-items",
                params={"datasetName": dataset, "page": page, "limit": 100},
            )
            items += answer.get("data", [])
            if page >= int(answer.get("meta", {}).get("totalPages", 1)):
                return items
            page += 1

    async def observations(self, trace_id: str) -> list[Json]:
        """A trace's observations as Langfuse filed them (v2: user, session, environment, release,
        token buckets), started within the last day."""
        now = time.time()  # noqa: TID251 - written before the clock rule
        answer = await self._request(
            "GET",
            "/api/public/v2/observations",
            params={
                "traceId": trace_id,
                "fromStartTime": _iso(now - 24 * 3600),
                "toStartTime": _iso(now + 3600),
                "fields": "basic,usage,trace_context",
                "limit": 100,
            },
        )
        found: list[Json] = answer.get("data", [])
        return found

    async def scores(self, score_id: str) -> list[Json]:
        """The score of that id, if Langfuse holds it (v3)."""
        answer = await self._request("GET", "/api/public/v3/scores", params={"id": score_id})
        found: list[Json] = answer.get("data", [])
        return found

    async def dataset_item(self, item_id: str) -> Json | None:
        """A dataset item by its id, or None when there is none."""
        found: Json | None = await self._request(
            "GET", f"/api/public/dataset-items/{quote(item_id, safe='')}", missing_ok=True
        )
        return found

    async def delete_dataset_item(self, item_id: str) -> None:
        """Delete a dataset item; one that isn't there is gone already."""
        await self._request(
            "DELETE", f"/api/public/dataset-items/{quote(item_id, safe='')}", missing_ok=True
        )

    async def delete_dataset_items_from(self, trace_ids: Sequence[str]) -> None:
        """Delete every dataset item made from one of these traces."""
        for trace_id in trace_ids:
            items: list[Json] = []
            page = 1
            while True:
                answer = await self._request(
                    "GET",
                    "/api/public/dataset-items",
                    params={"sourceTraceId": trace_id, "page": page, "limit": 100},
                )
                items += answer.get("data", [])
                if page >= int(answer.get("meta", {}).get("totalPages", 1)):
                    break
                page += 1
            for item in items:
                await self.delete_dataset_item(item["id"])

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: Json | None = None,
        params: Json | None = None,
        headers: dict[str, str] | None = None,
        missing_ok: bool = False,
    ) -> Any:
        try:
            answer = await self._http.request(
                method,
                f"{self._address}{path}",
                json=json,
                params=params,
                headers={**self._headers, **(headers or {})},
            )
        except httpx.HTTPError as error:
            raise LangfuseUnavailable(
                f"Langfuse is unreachable: {type(error).__name__}: {error}",
                uncertain=not isinstance(error, _NOT_TAKEN_ERRORS),
            ) from error
        if missing_ok and answer.status_code == 404:
            return None
        if answer.is_success:
            try:
                return answer.json() if answer.content else {}
            except ValueError as error:
                # Something else answers at this address (a page, a proxy): wait, as for a 404.
                raise LangfuseUnavailable(
                    f"Langfuse answered {answer.status_code} with what isn't JSON:"
                    f" {answer.text[:300]}",
                    uncertain=False,
                ) from error
        raise LangfuseUnavailable(
            f"Langfuse answered {answer.status_code}: {answer.text[:300]}",
            status=answer.status_code,
        )


def _dataset_path(name: str) -> str:
    """A dataset's path: its name one segment, whatever characters it holds."""
    return f"/api/public/v2/datasets/{quote(name, safe='')}"


def _iso(moment: float) -> str:
    return datetime.fromtimestamp(moment, UTC).isoformat().replace("+00:00", "Z")
