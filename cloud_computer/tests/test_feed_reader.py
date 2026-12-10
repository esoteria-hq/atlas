"""Typed feed transport tests HTTP bytes and DNS/socket boundaries without Chrome."""

import zlib
from collections.abc import Iterable
from pathlib import Path

import httpcore
import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.feed_network import FeedNetwork
from cloud_computer.keys import hash_of

KEY = "feed-service-test-key"
ASKER = {"session_id": "s1", "trigger": "chat", "task_id": "task1", "epoch": 1}


def test_atom_read_is_typed_bounded_without_browser_credentials(tmp_path: Path) -> None:
    body = (
        b'<feed xmlns="http://www.w3.org/2005/Atom"><title>Launches</title><entry>'
        b"<id>urn:launch:1</id><title>Launch</title>"
        b'<link href="https://publisher.example/posts/1"/>'
        b"<published>2026-10-10T12:00:00Z</published>"
        b"<updated>2026-10-11T10:00:00Z</updated><content>Public</content></entry></feed>"
    )

    async def resolve(host: str, port: int) -> tuple[str, ...]:
        assert host == "publisher.example" and port == 443
        return ("93.184.216.34",)

    backend = httpcore.AsyncMockBackend(
        [
            b"HTTP/1.1 200 OK\r\nContent-Length: "
            + str(len(body)).encode()
            + b'\r\nETag: "v1"\r\n\r\n'
            + body
        ]
    )
    app = create_app(
        data_dir=tmp_path, key_hash=hash_of(KEY), feed_network=FeedNetwork(resolve, backend)
    )
    with TestClient(app, headers={"Authorization": "Bearer " + KEY}) as client:
        assert client.post("/tasks/claim", json=ASKER).status_code == 200
        response = client.post(
            "/feeds/read", json={**ASKER, "url": "https://publisher.example/feed"}
        )
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["entries"][0]["id"] == "urn:launch:1"
        assert result["entries"][0]["url"] == "https://publisher.example/posts/1"
        assert result["entries"][0]["published_at"] != result["entries"][0]["updated_at"]
        assert result["etag"] == '"v1"'
        assert result["observed_at"]


def test_feed_dns_must_be_public_and_the_checked_address_is_the_socket_target(
    tmp_path: Path,
) -> None:
    destinations: list[str] = []

    class Sockets(httpcore.AsyncMockBackend):
        async def connect_tcp(
            self,
            host: str,
            port: int,
            timeout: float | None = None,  # noqa: ASYNC109 - httpcore's network backend interface names it so
            local_address: str | None = None,
            socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
        ):
            destinations.append(host)
            return await super().connect_tcp(host, port, timeout, local_address, socket_options)

    async def resolve(host: str, port: int) -> tuple[str, ...]:
        return ("93.184.216.34", "127.0.0.1") if host == "private.example" else ("93.184.216.34",)

    body = b"<rss><channel><title>Public</title></channel></rss>"
    network = FeedNetwork(
        resolve,
        Sockets(
            [b"HTTP/1.1 200 OK\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body]
        ),
    )
    with TestClient(
        create_app(data_dir=tmp_path, key_hash=hash_of(KEY), feed_network=network),
        headers={"Authorization": "Bearer " + KEY},
    ) as client:
        client.post("/tasks/claim", json=ASKER)
        assert (
            client.post(
                "/feeds/read", json={**ASKER, "url": "https://private.example/feed"}
            ).status_code
            == 422
        )
        assert destinations == []
        assert (
            client.post(
                "/feeds/read", json={**ASKER, "url": "https://publisher.example/feed"}
            ).status_code
            == 200
        )
        assert destinations == ["93.184.216.34"]


@pytest.mark.parametrize(
    "body,encoding",
    [
        (
            (
                b"<!DOCTYPE rss [<!ENTITY secret SYSTEM "
                b'"file:///etc/passwd">]><rss><channel>&secret;</channel></rss>'
            ),
            "identity",
        ),
        (
            (
                b"<rss><channel><xi:include "
                b'xmlns:xi="http://www.w3.org/2001/XInclude" '
                b'href="https://metadata.invalid"/></channel></rss>'
            ),
            "identity",
        ),
        (b"not XML", "identity"),
        (zlib.compress(b"x" * (2 * 1024 * 1024 + 1), wbits=31), "gzip"),
    ],
)
def test_hostile_or_oversized_feed_does_not_become_an_empty_success(
    tmp_path: Path, body: bytes, encoding: str
) -> None:
    async def resolve(host: str, port: int) -> tuple[str, ...]:
        return ("93.184.216.34",)

    backend = httpcore.AsyncMockBackend(
        [
            b"HTTP/1.1 200 OK\r\nContent-Length: "
            + str(len(body)).encode()
            + b"\r\nContent-Encoding: "
            + encoding.encode()
            + b"\r\n\r\n"
            + body
        ]
    )
    with TestClient(
        create_app(
            data_dir=tmp_path, key_hash=hash_of(KEY), feed_network=FeedNetwork(resolve, backend)
        ),
        headers={"Authorization": "Bearer " + KEY},
    ) as client:
        client.post("/tasks/claim", json=ASKER)
        response = client.post(
            "/feeds/read", json={**ASKER, "url": "https://publisher.example/feed"}
        )
        assert response.status_code == 422
        assert "entries" not in response.json()
        assert "file:///etc/passwd" not in response.text


def test_metadata_redirect_and_stopped_epoch_do_not_open_a_feed_socket(tmp_path: Path) -> None:
    destinations: list[str] = []

    async def resolve(host: str, port: int) -> tuple[str, ...]:
        destinations.append(host)
        return ("169.254.169.254",) if host == "169.254.169.254" else ("93.184.216.34",)

    backend = httpcore.AsyncMockBackend(
        [
            (
                b"HTTP/1.1 302 Found\r\nLocation: "
                b"https://169.254.169.254/latest/meta-data\r\nContent-Length: 0\r\n\r\n"
            )
        ]
    )
    with TestClient(
        create_app(
            data_dir=tmp_path, key_hash=hash_of(KEY), feed_network=FeedNetwork(resolve, backend)
        ),
        headers={"Authorization": "Bearer " + KEY},
    ) as client:
        client.post("/tasks/claim", json=ASKER)
        assert (
            client.post(
                "/feeds/read", json={**ASKER, "url": "https://publisher.example/feed"}
            ).status_code
            == 422
        )
        assert destinations == ["publisher.example", "169.254.169.254"]
        client.post("/tasks/stop", json=ASKER)
        destinations.clear()
        assert (
            client.post(
                "/feeds/read", json={**ASKER, "url": "https://publisher.example/feed"}
            ).status_code
            == 409
        )
        assert destinations == []
        assert (
            client.post(
                "/feeds/read",
                headers={"Authorization": "Bearer wrong"},
                json={**ASKER, "url": "https://publisher.example/feed"},
            ).status_code
            == 401
        )
        assert destinations == []


def test_redirect_cannot_claim_unchanged_after_validators_are_stripped(tmp_path: Path) -> None:
    async def resolve(host: str, port: int) -> tuple[str, ...]:
        return ("93.184.216.34",)

    responses = [
        b"HTTP/1.1 302 Found\r\nLocation: https://other.example/feed\r\nContent-Length: 0\r\n\r\n",
        b'HTTP/1.1 304 Not Modified\r\nETag: "other"\r\n\r\n',
    ]

    class Sockets(httpcore.AsyncMockBackend):
        async def connect_tcp(
            self,
            host: str,
            port: int,
            timeout: float | None = None,  # noqa: ASYNC109 - httpcore's network backend interface names it so
            local_address: str | None = None,
            socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
        ) -> httpcore.AsyncNetworkStream:
            return httpcore.AsyncMockStream([responses.pop(0)])

    backend = Sockets([])
    with TestClient(
        create_app(
            data_dir=tmp_path, key_hash=hash_of(KEY), feed_network=FeedNetwork(resolve, backend)
        ),
        headers={"Authorization": "Bearer " + KEY},
    ) as client:
        client.post("/tasks/claim", json=ASKER)
        response = client.post(
            "/feeds/read",
            json={**ASKER, "url": "https://publisher.example/feed", "etag": '"original"'},
        )
        assert response.status_code == 422


def test_feed_address_query_string_is_read_and_credentials_still_refused(tmp_path: Path) -> None:
    body = b'<feed xmlns="http://www.w3.org/2005/Atom"><title>Channel</title></feed>'

    async def resolve(host: str, port: int) -> tuple[str, ...]:
        assert host == "www.youtube.com" and port == 443
        return ("142.250.80.46",)

    backend = httpcore.AsyncMockBackend(
        [b"HTTP/1.1 200 OK\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body]
    )
    app = create_app(
        data_dir=tmp_path, key_hash=hash_of(KEY), feed_network=FeedNetwork(resolve, backend)
    )
    url = "https://www.youtube.com/feeds/videos.xml?channel_id=UCBR8-60-B28hp2BmDPdntcQ"
    with TestClient(app, headers={"Authorization": "Bearer " + KEY}) as client:
        assert client.post("/tasks/claim", json=ASKER).status_code == 200
        response = client.post("/feeds/read", json={**ASKER, "url": url})
        assert response.status_code == 200, response.text
        assert response.json()["url"] == url
        for private in (
            "https://rep:secret@www.youtube.com/feed",
            "https://www.youtube.com/feed?access_token=a1b2c3d4",
        ):
            refused = client.post("/feeds/read", json={**ASKER, "url": private})
            assert refused.status_code != 200


def test_rss_and_atom_enclosures_parse_into_structured_fields(tmp_path: Path) -> None:
    rss_body = (
        b'<rss version="2.0"><channel><title>Founder Podcast</title>'
        b"<item><guid>ep-1</guid><title>Episode 1</title>"
        b"<link>https://podcast.example/ep-1</link><description>Notes</description>"
        b'<enclosure url="https://cdn.example/ep-1.mp3" type="audio/mpeg" length="48123456"/>'
        b'<enclosure url="javascript:alert(1)" type="audio/mpeg" length="10"/>'
        b"</item>"
        b"<item><guid>ep-2</guid><title>Text Post</title>"
        b"<link>https://podcast.example/ep-2</link><description>No audio</description></item>"
        b"</channel></rss>"
    )
    atom_body = (
        b'<feed xmlns="http://www.w3.org/2005/Atom"><title>Audio Atom</title><entry>'
        b"<id>urn:ep:2</id><title>Episode 2</title>"
        b'<link rel="alternate" href="https://podcast.example/ep-2"/>'
        b'<link rel="enclosure" href="https://cdn.example/ep-2.m4a"'
        b' type="audio/mp4" length="9876"/>'
        b'<link rel="enclosure" href="https://cdn.example/ep-2.m4a"'
        b' type="audio/mp4" length="9876"/>'
        b"<summary>Atom audio notes</summary></entry></feed>"
    )

    async def resolve(host: str, port: int) -> tuple[str, ...]:
        return ("93.184.216.34",)

    responses = [
        b"HTTP/1.1 200 OK\r\nContent-Length: "
        + str(len(rss_body)).encode()
        + b"\r\n\r\n"
        + rss_body,
        b"HTTP/1.1 200 OK\r\nContent-Length: "
        + str(len(atom_body)).encode()
        + b"\r\n\r\n"
        + atom_body,
    ]

    class Sockets(httpcore.AsyncMockBackend):
        async def connect_tcp(
            self,
            host: str,
            port: int,
            timeout: float | None = None,  # noqa: ASYNC109 - httpcore's network backend interface names it so
            local_address: str | None = None,
            socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
        ) -> httpcore.AsyncNetworkStream:
            return httpcore.AsyncMockStream([responses.pop(0)])

    backend = Sockets([])
    app = create_app(
        data_dir=tmp_path, key_hash=hash_of(KEY), feed_network=FeedNetwork(resolve, backend)
    )
    with TestClient(app, headers={"Authorization": "Bearer " + KEY}) as client:
        assert client.post("/tasks/claim", json=ASKER).status_code == 200
        rss_resp = client.post(
            "/feeds/read", json={**ASKER, "url": "https://podcast.example/rss.xml"}
        )
        assert rss_resp.status_code == 200, rss_resp.text
        rss_entries = rss_resp.json()["entries"]
        assert rss_entries[0]["enclosures"] == [
            {"url": "https://cdn.example/ep-1.mp3", "media_type": "audio/mpeg", "length": 48123456}
        ]
        assert rss_entries[1]["enclosures"] == []

        atom_resp = client.post(
            "/feeds/read", json={**ASKER, "url": "https://podcast.example/atom.xml"}
        )
        assert atom_resp.status_code == 200, atom_resp.text
        atom_entries = atom_resp.json()["entries"]
        assert atom_entries[0]["enclosures"] == [
            {"url": "https://cdn.example/ep-2.m4a", "media_type": "audio/mp4", "length": 9876}
        ]
