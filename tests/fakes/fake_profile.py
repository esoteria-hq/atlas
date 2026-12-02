"""A stand-in profile that says who it is and echoes, so a test can see where a request landed."""

from dataclasses import dataclass, field

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

# An admin link's random part the fake profile never made.
NEVER_MADE = "0" * 64


@dataclass
class FakeProfile:
    """GET /whoami answers the profile's name and the Authorization it was sent, GET
    /whoami/device those, the Device id and kind the gateway named and the Account's name as it
    came (still encoded); GET
    /oauth/callback (a sign-in's return) its name and the query it got, 400 for code=forged;
    GET /connect/<link> (an admin link) its name and the path, 400 for a link of all zeros; GET
    /shared/<link> (a share) its name, the viewer the gateway named and any credential that came,
    404 for a link of all zeros
    (`NEVER_MADE`); POST /model-relay/<profile>/v1/responses (a coding job's model call) its name
    and the Authorization it was sent, 401 for a token of all zeros; POST
    /events/linear/<route> and /events/github/<route> answer and record what reached them, with
    the route (and GitHub's signature); POST
    /events/slack/<route> records the delivery and answers 403 for a connection ending `-gone`,
    503 for one ending `-busy`; POST /echo returns the body; WS /echo
    echoes text and bytes, answers the text `address` with the host and scheme its handshake was
    forwarded, and closes with code N on the text `close:N`; WS /mac-route (a Mac's traffic line)
    does the same. `close_codes` records each code the client closed with."""

    name: str
    close_codes: list[int] = field(default_factory=list[int])
    deliveries: list[dict[str, str]] = field(default_factory=list[dict[str, str]])

    def app(self) -> Starlette:
        return Starlette(
            routes=[
                Route("/whoami", self._whoami),
                Route("/whoami/device", self._device),
                Route("/oauth/callback", self._sign_in_return),
                Route("/connect/{link}", self._admin_link),
                Route("/shared/{link}", self._share),
                Route("/events/linear/{route}", self._linear_event, methods=["POST"]),
                Route("/events/github/{route}", self._github_event, methods=["POST"]),
                Route("/events/slack/{route}", self._slack_event, methods=["POST"]),
                Route("/events/{provider}/{route}", self._source_event, methods=["POST"]),
                Route("/event-receipts", self._event_receipts),
                Route("/echo", self._echo, methods=["POST"]),
                Route("/model-relay/{named}/v1/responses", self._model_relay, methods=["POST"]),
                WebSocketRoute("/echo", self._echo_socket),
                WebSocketRoute("/mac-route", self._echo_socket),
            ]
        )

    async def _whoami(self, request: Request) -> Response:
        return JSONResponse(
            {"profile": self.name, "authorization": request.headers.get("authorization")}
        )

    async def _model_relay(self, request: Request) -> Response:
        authorization = request.headers.get("authorization")
        status = 401 if authorization == f"Bearer {NEVER_MADE}" else 200
        return JSONResponse(
            {"profile": self.name, "authorization": authorization}, status_code=status
        )

    async def _device(self, request: Request) -> Response:
        return JSONResponse(
            {
                "profile": self.name,
                "authorization": request.headers.get("authorization"),
                "device": request.headers.get("x-atlas-device"),
                "kind": request.headers.get("x-atlas-device-kind"),
                "account_name": request.headers.get("x-atlas-account-name"),
                "plan": request.headers.get("x-atlas-plan"),
            }
        )

    async def _sign_in_return(self, request: Request) -> Response:
        # A code of "forged" stands for a state this profile never handed out.
        status = 400 if request.query_params.get("code") == "forged" else 200
        named = request.headers.get("x-atlas-device")
        return JSONResponse(
            {
                "profile": self.name,
                "query": request.url.query,
                **({"device": named} if named else {}),
            },
            status_code=status,
        )

    async def _admin_link(self, request: Request) -> Response:
        status = 400 if request.path_params["link"].endswith(NEVER_MADE) else 200
        return JSONResponse({"profile": self.name, "path": request.url.path}, status_code=status)

    async def _share(self, request: Request) -> Response:
        """A share's page: who the gateway says is viewing, and what of the viewer's own
        credentials reached this profile (none should); 404 for a link of all zeros."""
        link = request.path_params["link"]
        if link.endswith("0" * 64):
            return JSONResponse({"ended": True}, status_code=404)
        return JSONResponse(
            {
                "profile": self.name,
                "path": request.url.path,
                "viewer": request.headers.get("x-atlas-viewer"),
                "cookie": request.headers.get("cookie"),
                "authorization": request.headers.get("authorization"),
            }
        )

    async def _linear_event(self, request: Request) -> Response:
        answer = {
            "profile": self.name,
            "body": (await request.body()).decode(),
            "connection": request.headers.get("x-atlas-linear-connection", ""),
        }
        self.deliveries.append({**answer, "route": request.path_params["route"]})
        return JSONResponse(answer)

    async def _github_event(self, request: Request) -> Response:
        answer = {
            "profile": self.name,
            "body": (await request.body()).decode(),
            "connection": request.headers.get("x-atlas-github-connection", ""),
            "signature": request.headers.get("x-hub-signature-256", ""),
        }
        self.deliveries.append({**answer, "route": request.path_params["route"]})
        return JSONResponse(answer)

    async def _source_event(self, request: Request) -> Response:
        return JSONResponse(
            {
                "profile": self.name,
                "provider": request.path_params["provider"],
                "body": (await request.body()).decode(),
                "query": request.url.query,
                "authorization": request.headers.get("authorization"),
                "channel": request.headers.get("x-goog-channel-token"),
                "route": request.path_params["route"],
            }
        )

    async def _slack_event(self, request: Request) -> Response:
        self.deliveries.append(
            {
                "body": (await request.body()).decode(),
                "connection": request.headers.get("x-atlas-slack-connection", ""),
            }
        )
        status = {"gone": 403, "busy": 503}.get(
            request.headers.get("x-atlas-slack-connection", "").rsplit("-", 1)[-1], 202
        )
        return JSONResponse({"accepted": status == 202, "duplicate": False}, status_code=status)

    async def _event_receipts(self, request: Request) -> Response:
        return JSONResponse({"deliveries": self.deliveries})

    async def _echo(self, request: Request) -> Response:
        return Response(await request.body(), media_type="application/octet-stream")

    async def _echo_socket(self, socket: WebSocket) -> None:
        offered = socket.scope.get("subprotocols", [])
        await socket.accept(subprotocol=offered[0] if offered else None)
        try:
            while True:
                message = await socket.receive()
                if message["type"] == "websocket.disconnect":
                    self.close_codes.append(message.get("code", 1000))
                    return
                if message.get("bytes") is not None:
                    await socket.send_bytes(message["bytes"])
                elif message.get("text") == "address":
                    forwarded = socket.headers
                    await socket.send_text(
                        f"{forwarded.get('x-forwarded-proto')}://{forwarded.get('x-forwarded-host')}"
                    )
                elif message.get("text") == "plan":
                    await socket.send_text(str(socket.headers.get("x-atlas-plan")))
                elif str(message.get("text")).startswith("close:"):
                    await socket.close(code=int(message["text"].removeprefix("close:")))
                    return
                else:
                    await socket.send_text(f"{self.name}: {message['text']}")
        except WebSocketDisconnect as gone:
            self.close_codes.append(gone.code)
