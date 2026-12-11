"""The real gateway's HTTPS boundary as seen by installed-server conformance."""

import http.client
import socket
import ssl
import urllib.parse


class Caddy:
    """HTTPS to this machine's Caddy under the server's domain, the way a user's desktop arrives."""

    def __init__(self, domain: str) -> None:
        self.domain = domain
        # localhost (CI) is served by Caddy's own CA; a real domain must present a real certificate.
        self.context = (
            ssl._create_unverified_context()  # pyright: ignore[reportPrivateUsage] - a conformance run trusts its own throwaway certificate
            if domain == "localhost"
            else ssl.create_default_context()
        )

    def get(self, path: str, token: str | None = None, **headers: str) -> tuple[int, bytes]:
        return self.request("GET", path, token, **headers)

    def request(
        self, method: str, path: str, token: str | None = None, **headers: str
    ) -> tuple[int, bytes]:
        status, _, body = self._send(method, path, None, token, headers)
        return status, body

    def answer_header(self, path: str, name: str) -> str:
        """The header `name` on the answer to a GET of `path`, empty when it has none."""
        _, answered, _ = self._send("GET", path, None, None, {})
        return answered.get(name) or ""

    def post_form(self, path: str, form: dict[str, str]) -> tuple[int, str]:
        """POST `form` without a token, as a provider's page sends a sign-in back: the status and
        where the answer sends the browser on."""
        body = urllib.parse.urlencode(form).encode()
        kind = {"Content-Type": "application/x-www-form-urlencoded"}
        status, answered, _ = self._send("POST", path, body, None, kind)
        return status, answered.get("Location") or ""

    def _send(
        self, method: str, path: str, body: bytes | None, token: str | None, headers: dict[str, str]
    ) -> tuple[int, http.client.HTTPMessage, bytes]:
        raw = socket.create_connection(("127.0.0.1", 443), timeout=10)
        connection = http.client.HTTPSConnection(self.domain, timeout=10, context=self.context)
        connection.sock = self.context.wrap_socket(raw, server_hostname=self.domain)
        if token:
            headers["Authorization"] = f"Bearer {token}"
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        answer = response.read()
        connection.close()
        return response.status, response.headers, answer
