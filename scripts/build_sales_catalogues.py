"""Pin every published native sales API operation; refresh explicitly, never during a run.

Run with `uv run python scripts/build_sales_catalogues.py`. HubSpot's public discovery index
selects the latest release of each API. All downloads finish before any catalogue is replaced.
"""

import gzip
import json
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import yaml
from catalogue_steps import CATALOGUES, Json, fetched

OUT = CATALOGUES / "sales"
SOURCES = {
    "clay": ("https://developers.clay.com/openapi.json",),
    "instantly": ("https://api.instantly.ai/openapi/api_v2.json",),
    "pipedrive": (
        "https://developers.pipedrive.com/docs/api/v1/openapi.yaml",
        "https://developers.pipedrive.com/docs/api/v1/openapi-v2.yaml",
    ),
}
HUBSPOT_INDEX = "https://api.hubspot.com/public/api/spec/v1/specs"
VERBS = frozenset({"get", "post", "put", "patch", "delete", "head", "options"})


def downloaded(url: str) -> Json:
    return yaml.safe_load(fetched(url, timeout=60))


def compact(document: Json, source: str, prefix: str = "") -> Json:
    operations: list[Json] = []
    server = str(document.get("servers", [{"url": ""}])[0]["url"])
    base = "/public/v0" if urlsplit(server).hostname == "api.clay.com" else ""
    if "pipedrive" in server:
        base = "/api/v2" if "v2" in source else "/api/v1"
    for path, item in document["paths"].items():
        for verb, operation in item.items():
            if verb not in VERBS:
                continue
            parameters = item.get("parameters", []) + operation.get("parameters", [])
            about = operation.get("summary") or operation.get("description") or path
            operations.append(
                {
                    "id": prefix + operation.get("operationId", verb + "_" + path),
                    "method": verb.upper(),
                    "path": base + path,
                    "about": re.sub(r"\s+", " ", about)[:1200],
                    "parameters": parameters,
                    "requestBody": operation.get("requestBody", {}),
                    "reads": verb in {"get", "head", "options"},
                    "tags": operation.get("tags", []),
                    "security": operation.get("security", document.get("security", [])),
                }
            )
    return {
        "source": source,
        "components": document.get("components", {}),
        "operations": operations,
    }


def main() -> None:
    index = downloaded(HUBSPOT_INDEX)
    hubspot: list[tuple[str, str]] = []
    for api in index["results"]:
        versions = api["versions"]
        selected = next((v for v in versions if v["stage"] == "LATEST"), versions[0])
        prefix = re.sub(r"[^a-z0-9]+", "_", api["group"].lower() + "_" + api["name"].lower())
        hubspot.append((selected["openApi"], prefix + "__"))
    requests = [(provider, url, "") for provider, urls in SOURCES.items() for url in urls]
    requests += [("hubspot", url, prefix) for url, prefix in hubspot]
    with ThreadPoolExecutor(max_workers=8) as pool:
        documents = list(pool.map(downloaded, (url for _, url, _ in requests)))
    catalogues: dict[str, list[Json]] = {}
    for (provider, url, prefix), document in zip(requests, documents, strict=True):
        catalogues.setdefault(provider, []).append(compact(document, url, prefix))
    OUT.mkdir(parents=True, exist_ok=True)
    for provider, documents in catalogues.items():
        path = OUT / f"{provider}.json.gz"
        raw = (json.dumps({"documents": documents}, separators=(",", ":")) + "\n").encode("utf-8")
        path.write_bytes(gzip.compress(raw, compresslevel=9, mtime=0))
        print(provider, sum(len(d["operations"]) for d in documents), path)
    write_reads()


def write_reads() -> None:
    """Keep the leaf action policy independent of HTTP/integration modules."""
    from atlas.integrations.sales_catalogue import operations
    from atlas.sales_policy import operation_runs

    reads: dict[str, Json] = {}
    for provider in (*SOURCES, "hubspot", "salesforce"):
        permissions = {
            o.id: operation_runs(provider, o.id, method=o.method, path=o.path)
            for o in operations(provider).values()
        }
        reads[provider] = {
            kind: sorted(name for name, runs in permissions.items() if runs == kind)
            for kind in ("reads", "never")
        }
    (OUT.parents[2] / "sales_operations.json").write_text(
        json.dumps(reads, separators=(",", ":")) + "\n"
    )


if __name__ == "__main__":
    main()
