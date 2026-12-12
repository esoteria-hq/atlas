"""One-time pairing on a self-hosted Atlas. Only the primary bearer may invite a device."""

import hmac
import re
from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.responses import JSONResponse, Response

from atlas import config, profile_tokens
from atlas.api import callback_body
from atlas.bearer import authenticated_by_cookie, presented_token, token_digest

_PRIVATE = {"Cache-Control": "no-store"}


class _Exchange(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    ticket: str = Field(pattern=r"^[a-zA-Z0-9_-]{43}$")
    name: str = Field(min_length=1, max_length=80)


class _Issue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    server_url: str = Field(min_length=1, max_length=2048)


def _bearer(request: Request) -> str:
    if not config.self_hosted():
        raise HTTPException(404)
    token = presented_token(request.scope)
    if not token or authenticated_by_cookie(request.scope):
        raise HTTPException(403)
    return token_digest(token)


async def _request_grant(request: Request) -> _Exchange:
    if not config.self_hosted():
        raise HTTPException(404)
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415)
    raw = await callback_body.read(request, 2048)
    if raw is None:
        raise HTTPException(413)
    try:
        grant = _Exchange.model_validate_json(raw)
    except ValidationError:
        raise HTTPException(400) from None
    if not grant.name.isprintable():
        raise HTTPException(400)
    return grant


def add_routes(
    app: FastAPI, clock: Callable[[], datetime], close_for: Callable[[str], None]
) -> None:
    @app.post("/pairing/tickets")
    async def issue(request: Request, body: _Issue) -> JSONResponse:
        try:
            code = profile_tokens.pairing_code(body.server_url, clock(), issuer=_bearer(request))
        except PermissionError:
            raise HTTPException(403) from None
        except ValueError:
            raise HTTPException(400, "Use your Atlas HTTPS address.") from None
        return JSONResponse(
            {"code": code, "expires_in": profile_tokens.PAIRING_SECONDS}, headers=_PRIVATE
        )

    @app.post("/pairing/exchange")
    async def exchange(request: Request) -> JSONResponse:
        grant = await _request_grant(request)
        result = profile_tokens.exchange_ticket(grant.ticket, grant.name, clock())
        if result is None:
            raise HTTPException(401, "Connect code expired or invalid.", headers=_PRIVATE)
        device, token = result
        return JSONResponse({"device_id": device.id, "token": token}, headers=_PRIVATE)

    @app.get("/pairing/devices")
    async def devices(request: Request) -> JSONResponse:
        digest = _bearer(request)
        records = [
            {
                "id": device.id,
                "name": device.name,
                "created_at": device.created_at,
                "current": hmac.compare_digest(device.sha256, digest),
            }
            for device in profile_tokens.list_device_tokens()
        ]
        owner = hmac.compare_digest(digest, profile_tokens.primary_token_hash())
        return JSONResponse({"devices": records, "can_manage": owner}, headers=_PRIVATE)

    @app.delete("/pairing/devices/{device_id}")
    async def revoke(request: Request, device_id: str) -> Response:
        if not hmac.compare_digest(_bearer(request), profile_tokens.primary_token_hash()):
            raise HTTPException(403)
        removed = (
            profile_tokens.revoke_device_token(device_id)
            if re.fullmatch(r"[a-f0-9]{12}", device_id)
            else None
        )
        if removed is None:
            raise HTTPException(404)
        close_for(removed.sha256)
        return Response(status_code=204)
