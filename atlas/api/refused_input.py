"""A request refused for its shape is answered with where and why, never with what was sent, so no
submitted value comes back in the answer."""

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


async def refused_input(_request: Request, refused: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        {
            "detail": [
                {"type": each["type"], "loc": list(each["loc"]), "msg": each["msg"]}
                for each in refused.errors()
            ]
        },
        status_code=422,
    )
