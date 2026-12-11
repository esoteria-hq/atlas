"""The release endpoint (docs/adr/2026-10-10-a-cloud-computer-takes-its-release-from-the-server.md):
HTTP on the server's private address where each cloud computer, as it boots, takes its key's hash
(`GET /machine`) and the server's release of its service (`GET /bundle.tar.gz`).
A machine is known by its private address, which AWS doesn't let another machine send from;
any other address is answered 404. One secret passes, while Web Bot Auth is switched on: Atlas's
request-signing key, the same for every machine, which only root on a machine can ask for (the
firewall keeps Chrome and the terminal off the server's private address)
(docs/adr/2026-10-29-the-cloud-browser-signs-its-requests-with-atlass-key.md)."""

import hashlib
import io
import tarfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response

from atlas.machines.records import MachineRecord, Records

# What of a release the machine takes: the service's project (its tests left out) and the
# scripts that install it.
_SERVICE = "cloud_computer"
_PROVISIONING = "infra/cloud-computer"
_LEFT_OUT = {"tests", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache"}


def create_release_endpoint(
    records: Records,
    release_root: Path,
    *,
    release: Callable[[], str],
    web_bot_auth: Callable[[], dict[str, str] | None] = lambda: None,
) -> FastAPI:
    """The endpoint, serving the release at `release_root` (the server's live one), stamped
    `release()`, and the signing key and key directory `web_bot_auth()` gives (none: off)."""
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    bundles: dict[str, bytes] = {}

    def machine_at(request: Request) -> MachineRecord:
        address = request.client.host if request.client else ""
        found = next((r for r in records.release_machines() if r.address == address), None)
        if found is None:
            raise HTTPException(404)
        return found

    @app.get("/machine")
    def machine(request: Request) -> dict[str, Any]:
        record = machine_at(request)
        key_sha256 = hashlib.sha256(record.key.encode()).hexdigest()
        answer: dict[str, Any] = {"release": release(), "key_sha256": key_sha256}
        if signing := web_bot_auth():
            answer["web_bot_auth"] = signing
        for profile in records.machines():
            state = records.maintenance(profile)
            if state.get("candidate", {}).get("machine_id") == record.machine_id:
                answer["restore_plan"] = state["restore_plan"]
        return answer

    @app.get("/bundle.tar.gz")
    def bundle(request: Request) -> Response:
        machine_at(request)
        stamp = release()
        if stamp not in bundles:
            bundles.clear()
            bundles[stamp] = _bundle(release_root, stamp)
        return Response(bundles[stamp], media_type="application/gzip")

    return app


def _bundle(release_root: Path, stamp: str) -> bytes:
    """cloud-computer/{cloud_computer, infra, cloud_computer/RELEASE} as a .tar.gz."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        archive.add(release_root / _SERVICE, arcname=f"cloud-computer/{_SERVICE}", filter=_kept)
        archive.add(release_root / _PROVISIONING, arcname="cloud-computer/infra", filter=_kept)
        info = tarfile.TarInfo(f"cloud-computer/{_SERVICE}/RELEASE")
        text = f"{stamp}\n".encode()
        info.size, info.mode = len(text), 0o644
        archive.addfile(info, io.BytesIO(text))
    return out.getvalue()


def _kept(member: tarfile.TarInfo) -> tarfile.TarInfo | None:
    return None if set(Path(member.name).parts) & _LEFT_OUT else member
