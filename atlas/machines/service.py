"""`atlas machines`: the broker as the server runs it (atlas-machines.service, root). Its socket
for root and the profiles, its watch once a minute, and, once AWS settings exist, the release
endpoint on the server's private address."""

import asyncio
import logging
import os
from pathlib import Path

import uvicorn

from atlas import paths, web_bot_auth
from atlas.machines.aws import AwsSettings, Ec2Fleet
from atlas.machines.broker import (
    AWAKE_HOURS_A_MONTH,
    FOLLOWS,
    SNAPSHOT_EVERY,
    SNAPSHOT_KEEP,
    SNAPSHOT_KEEP_ALL,
    SNAPSHOT_MAX_COUNT,
    WATCH_EVERY,
    Broker,
)
from atlas.machines.probe import HttpIdleControl, probe, quiesce
from atlas.machines.records import Records
from atlas.machines.release_endpoint import create_release_endpoint
from atlas.machines.socket import serve_broker

logger = logging.getLogger(__name__)

# Where booting machines reach the release endpoint, on the server's private address.
RELEASE_ENDPOINT_PORT = 8791


async def run(release_root: Path) -> None:
    """Serve until stopped; `release_root` is the server's live release (`paths.LIVE_RELEASE`)."""
    settings = AwsSettings.load(paths.MACHINE_SETTINGS)
    if settings is None:
        logger.warning("no %s: profiles get no cloud computer", paths.MACHINE_SETTINGS)
    records = Records(paths.MACHINE_RECORDS)

    def release() -> str:
        stamp = release_root / "RELEASE"
        return stamp.read_text().strip() if stamp.is_file() else "development"

    fleet = Ec2Fleet(settings) if settings else None
    hours = settings.awake_hours_a_month if settings else AWAKE_HOURS_A_MONTH
    broker = Broker(
        fleet,
        records,
        probe,
        awake_hours=hours,
        quiesce=quiesce,
        idle=HttpIdleControl(),
        idle_after=settings.idle_grace_seconds if settings else 300,
        computer_hour_usd=settings.computer_hour_usd if settings else 0,
        storage_month_usd=settings.storage_month_usd if settings else 0,
        server_month_usd=settings.server_month_usd if settings else 0,
        snapshot_every=settings.snapshot_every_minutes * 60 if settings else SNAPSHOT_EVERY,
        snapshot_keep=settings.snapshot_keep_days * 24 * 3600 if settings else SNAPSHOT_KEEP,
        snapshot_keep_all=(
            settings.snapshot_keep_all_hours * 3600 if settings else SNAPSHOT_KEEP_ALL
        ),
        snapshot_max_count=settings.snapshot_max_count if settings else SNAPSHOT_MAX_COUNT,
    )
    server = await serve_broker(broker.answer, paths.MACHINE_BROKER_SOCKET, waits=FOLLOWS)
    running = [server.serve_forever(), _keep_watch(broker)]
    if settings is not None:
        signing_on = settings.web_bot_auth
        endpoint = create_release_endpoint(
            records,
            release_root,
            release=release,
            web_bot_auth=lambda: web_bot_auth.for_machines(
                signing_on, os.environ, paths.SERVER_URL
            ),
        )
        config = uvicorn.Config(
            endpoint,
            host=settings.private_address,
            port=RELEASE_ENDPOINT_PORT,
            access_log=False,
            log_level="warning",
        )
        running.append(uvicorn.Server(config).serve())
    await asyncio.gather(*running)


async def _keep_watch(broker: Broker) -> None:
    while True:
        await asyncio.sleep(WATCH_EVERY)  # noqa: TID251 - a fixed-interval poll; tests count its passes
        try:
            await broker.watch()
        except Exception:  # AWS or a machine failing one watch mustn't end the next
            logger.exception("the broker's watch failed")
