"""A fake of the user's Langfuse, served to httpx in-process: it keeps every OTLP export it is
sent, the traces it is asked to delete, the scores written and the dataset items saved, and it can
be down (every request a 503) until a test brings it back, or take a request and lose its answer
(a read timeout after it was taken, so the sender can't tell whether it went).

    fake = FakeLangfuse()
    async with fake.client() as client: ...      # an httpx.AsyncClient on it
    fake.traces()                                # each trace sent, by id: its spans
    fake.down = True
    fake.answer_next = [404, 413]                # the next requests answered so, whatever they are
    fake.lose_answer_next = 1                    # the next request taken, then its answer lost
"""

import base64
import gzip
import json
from collections import defaultdict
from typing import Any
from urllib.parse import unquote

import httpx

type Json = dict[str, Any]

ADDRESS = "http://langfuse.test"
PUBLIC_KEY = "pk-lf-test"
SECRET_KEY = "sk-lf-test"


class FakeLangfuse:
    def __init__(self) -> None:
        self.down = False
        # How many OTLP exports to refuse outright (a 400) before taking them again.
        self.refuse_next = 0
        # Statuses to answer the next requests with (any path), first first, before taking them.
        self.answer_next: list[int] = []
        # How many requests to take as usual and then time out reading the answer of.
        self.lose_answer_next = 0
        self.exports: list[Json] = []
        self.export_wire_bytes: list[int] = []
        self.export_encodings: list[str | None] = []
        self.deleted: list[str] = []
        self.scores: list[Json] = []
        self.datasets: dict[str, dict[str, Json]] = defaultdict(dict)
        self.unauthorized = 0

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self._taken_then_lost))

    def _taken_then_lost(self, request: httpx.Request) -> httpx.Response:
        answer = self._handle(request)
        if self.lose_answer_next > 0 and answer.is_success:
            self.lose_answer_next -= 1
            raise httpx.ReadTimeout("the fake took it, then its answer was lost", request=request)
        return answer

    def traces(self) -> dict[str, list[Json]]:
        """Every span sent, by its trace id, in the order sent."""
        found: dict[str, list[Json]] = defaultdict(list)
        for export in self.exports:
            for resource in export["resourceSpans"]:
                for scope in resource["scopeSpans"]:
                    for span in scope["spans"]:
                        found[span["traceId"]].append(span)
        return dict(found)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            return httpx.Response(503, text="Langfuse is restarting")
        expected = base64.b64encode(f"{PUBLIC_KEY}:{SECRET_KEY}".encode()).decode()
        if request.headers.get("authorization") != f"Basic {expected}":
            self.unauthorized += 1
            return httpx.Response(401)
        if self.answer_next:
            return httpx.Response(self.answer_next.pop(0), text="the fake answered so")
        path, method = request.url.path, request.method
        raw = request.content
        wire_len = len(raw)
        encoding = request.headers.get("content-encoding")
        if raw and (encoding or "").strip().lower() == "gzip":
            raw = gzip.decompress(raw)
            request._content = raw  # pyright: ignore[reportPrivateUsage] - subclasses inspect request.content after _handle
        body: Json = json.loads(raw) if raw else {}
        if path == "/api/public/otel/v1/traces" and method == "POST":
            assert request.headers["x-langfuse-ingestion-version"] == "4"
            if self.refuse_next > 0:
                self.refuse_next -= 1
                return httpx.Response(400, text="a span attribute is too large")
            self.export_wire_bytes.append(wire_len)
            self.export_encodings.append(encoding)
            self.exports.append(body)
            return httpx.Response(200, json={})
        if path == "/api/public/v2/observations" and method == "GET":
            return httpx.Response(200, json={"data": self.observations(request), "meta": {}})
        if path == "/api/public/v3/scores" and method == "GET":
            wanted = request.url.params.get("id", "").split(",")
            found = [score for score in self.scores if score["id"] in wanted]
            return httpx.Response(200, json={"data": found, "meta": {}})
        if path == "/api/public/traces" and method == "DELETE":
            self.deleted += body["traceIds"]
            return httpx.Response(200, json={"message": "Traces deleted"})
        if path == "/api/public/scores" and method == "POST":
            # Sent again with the same id and timestamp, a score replaces the one before.
            self.scores = [score for score in self.scores if score["id"] != body["id"]] + [body]
            return httpx.Response(200, json={"id": body.get("id")})
        if path.startswith("/api/public/scores/") and method == "DELETE":
            score_id = path.rsplit("/", 1)[1]
            self.scores = [score for score in self.scores if score["id"] != score_id]
            return httpx.Response(200, json={})
        return self._datasets(request, path, method, body)

    def observations(self, request: httpx.Request) -> list[Json]:
        """A trace's spans not deleted, as Langfuse's v2 observations read them back."""
        trace_id = request.url.params.get("traceId")
        if trace_id in self.deleted:
            return []
        found: list[Json] = []
        for span in self.traces().get(trace_id or "", []):
            said = {each["key"]: next(iter(each["value"].values())) for each in span["attributes"]}
            found.append(
                {
                    "id": span["spanId"],
                    "traceId": span["traceId"],
                    "parentObservationId": span.get("parentSpanId"),
                    "type": str(said.get("langfuse.observation.type", "span")).upper(),
                    "name": span["name"],
                    "userId": said.get("langfuse.user.id"),
                    "sessionId": said.get("langfuse.session.id"),
                    "environment": said.get("langfuse.environment", "default"),
                    "release": said.get("langfuse.release"),
                    "usageDetails": json.loads(
                        said.get("langfuse.observation.usage_details", "{}")
                    ),
                }
            )
        return found

    def experiment_items(self) -> list[Json]:
        """Each root span sent as an experiment's item: its attributes, by key."""
        found: list[Json] = []
        for spans in self.traces().values():
            for span in spans:
                said = {
                    each["key"]: next(iter(each["value"].values())) for each in span["attributes"]
                }
                if "langfuse.experiment.item.id" in said:
                    found.append(said)
        return found

    def _datasets(
        self, request: httpx.Request, path: str, method: str, body: Json
    ) -> httpx.Response:
        if path.startswith("/api/public/v2/datasets/") and method == "GET":
            # The name is one path segment, however it reads: taken encoded, then decoded.
            name = unquote(request.url.raw_path.decode().split("?")[0].rsplit("/", 1)[1])
            if name not in self.datasets:
                return httpx.Response(404)
            return httpx.Response(200, json={"id": f"dataset-{name}", "name": name})
        if path == "/api/public/v2/datasets" and method == "POST":
            self.datasets.setdefault(body["name"], {})
            return httpx.Response(200, json={"name": body["name"]})
        if path == "/api/public/dataset-items" and method == "POST":
            self.datasets[body["datasetName"]][body["id"]] = body
            return httpx.Response(200, json=body)
        if path == "/api/public/dataset-items" and method == "GET":
            items = [
                item
                for name, saved in self.datasets.items()
                for item in saved.values()
                if request.url.params.get("datasetName") in (None, name)
                and request.url.params.get("sourceTraceId") in (None, item.get("sourceTraceId"))
            ]
            return httpx.Response(200, json={"data": items, "meta": {"totalPages": 1}})
        if path.startswith("/api/public/dataset-items/") and method == "GET":
            item_id = path.rsplit("/", 1)[1]
            for saved in self.datasets.values():
                if item_id in saved:
                    return httpx.Response(200, json=saved[item_id])
            return httpx.Response(404)
        if path.startswith("/api/public/dataset-items/") and method == "DELETE":
            item_id = path.rsplit("/", 1)[1]
            for saved in self.datasets.values():
                saved.pop(item_id, None)
            return httpx.Response(200, json={})
        return httpx.Response(404, text=f"The fake has no {method} {path}")
