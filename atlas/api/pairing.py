"""One-time pairing on a self-hosted Atlas. Only the primary bearer may invite a device."""

from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.responses import JSONResponse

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


def add_routes(app: FastAPI, clock: Callable[[], datetime]) -> None:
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
        if not config.self_hosted():
            raise HTTPException(404)
        if (
            request.headers.get("content-type", "").split(";")[0].strip().lower()
            != "application/json"
        ):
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
        result = profile_tokens.exchange_ticket(grant.ticket, grant.name, clock())
        if result is None:
            raise HTTPException(401, "Pairing code expired or invalid.", headers=_PRIVATE)
        device, token = result
        return JSONResponse({"device_id": device.id, "token": token}, headers=_PRIVATE)
