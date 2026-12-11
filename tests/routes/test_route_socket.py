"""The route broker's socket: like the machine broker's, the kernel says who asks; someone who is
no profile is refused, and a profile with no broker hears its notices can't be routed."""

import os
from pathlib import Path

import pytest

from atlas.integrations.route_broker import NotRouted, RouteBroker
from atlas.machines.socket import serve_broker
from atlas.routes.broker import RouteBroker as Broker
from atlas.routes.settings import RouteSettings
from tests.fakes.unix_server import short_dir
from tests.routes.test_route_broker import Vendors

pytestmark = pytest.mark.anyio


@pytest.mark.skipif(os.geteuid() == 0, reason="root is answered")
async def test_someone_who_is_no_profile_is_refused(tmp_path: Path) -> None:
    broker = Broker(
        lambda: RouteSettings("https://atlas.example.com"),
        Vendors(),
        tmp_path / "registry.json",
        tmp_path / "registry.lock",
        group=None,
    )
    with short_dir() as directory:
        socket = directory / "routes.sock"
        server = await serve_broker(broker.answer, socket, refused="Only profiles.")
        try:
            with pytest.raises(NotRouted, match="Only profiles."):
                await RouteBroker(socket).route("graph", "a" * 32, "c-1")
        finally:
            server.close()
            await server.wait_closed()


async def test_a_profile_off_the_server_has_no_broker_to_ask() -> None:
    with short_dir() as directory:
        broker = RouteBroker(directory / "missing.sock")

        assert not broker.present()
        with pytest.raises(NotRouted, match="didn't answer"):
            await broker.forget("c-1")
