"""The frames the engine writes by hand on the Mac route, the relay's `ping` and the stand-in
tunnel endpoint's `ping` and `pong`, are the cloud computer's own."""

import json
from pathlib import Path
from typing import Any

from atlas.api.mac_route_ws import ping_frame

_EXAMPLES = Path(__file__).parents[2] / "cloud_computer" / "tests" / "tunnel_frames.json"


def example(kind: str) -> tuple[int, bytes]:
    examples: list[dict[str, Any]] = json.loads(_EXAMPLES.read_text())["frames"]
    [found] = [each for each in examples if each["frame"]["type"] == kind]
    return found["frame"]["nonce"], bytes.fromhex(found["hex"].replace(" ", ""))


def test_the_relays_ping_is_the_tunnels_ping() -> None:
    nonce, encoded = example("ping")

    assert ping_frame(nonce) == encoded


def test_the_relays_ping_wraps_its_nonce_to_four_bytes() -> None:
    nonce, encoded = example("pong")

    assert ping_frame(nonce + 2**32)[5:] == encoded[5:]
