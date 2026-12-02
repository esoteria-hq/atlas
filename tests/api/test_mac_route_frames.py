"""The frames the engine writes by hand on the Mac route, the relay's `ping` and the stand-in
tunnel endpoint's `ping` and `pong`, are the cloud computer's own: each matches its example in
`cloud_computer/tests/tunnel_frames.json`, which the engine reads rather than imports."""

import json
from pathlib import Path
from typing import Any

from atlas.api.mac_route_ws import ping_frame
from tests.fakes.fake_tunnel_endpoint import PING, PONG

_EXAMPLES = Path(__file__).parents[2] / "cloud_computer" / "tests" / "tunnel_frames.json"


def example(kind: str) -> tuple[int, bytes]:
    """The nonce and bytes of the example frame of `kind`."""
    examples: list[dict[str, Any]] = json.loads(_EXAMPLES.read_text())["frames"]
    [found] = [each for each in examples if each["frame"]["type"] == kind]
    return found["frame"]["nonce"], bytes.fromhex(found["hex"].replace(" ", ""))


def test_the_relays_ping_is_the_tunnels_ping() -> None:
    nonce, encoded = example("ping")

    assert ping_frame(nonce) == encoded


def test_the_relays_ping_wraps_its_nonce_to_four_bytes() -> None:
    nonce, encoded = example("pong")

    assert ping_frame(nonce + 2**32)[5:] == encoded[5:]


def test_the_stand_in_endpoints_ping_and_pong_are_the_tunnels() -> None:
    ping_nonce, ping = example("ping")
    pong_nonce, pong = example("pong")

    assert PING + ping_nonce.to_bytes(4, "big") == ping
    assert PONG + pong_nonce.to_bytes(4, "big") == pong
