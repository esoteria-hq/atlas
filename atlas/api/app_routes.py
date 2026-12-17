"""The routes the engine's app serves besides its chat socket: the desktop's HTTP routes, the
sources' event callbacks, and a Mac's traffic line (`create_app` adds them)."""

import socket
import subprocess
import sys
from collections.abc import Awaitable, Callable

from fastapi import FastAPI

from atlas import __version__, paths
from atlas.api import (
    coding_job_cards,
    custom_webhook_events,
    github_events,
    google_events,
    graph_events,
    linear_events,
    mac_coding_jobs,
    messaging_callbacks,
    pagerduty_events,
    slack_events,
)
from atlas.api.answer_headers import AnswerHeaders
from atlas.api.auth import OpenSockets, RequireProfileToken, add_sign_out_route
from atlas.api.background_loops import BackgroundLoops
from atlas.api.compatibility import RequireDesktopVersion, compatibility
from atlas.api.contracts.health import Health
from atlas.api.debug_reports import add_debug_report_routes
from atlas.api.desktop_crashes import add_desktop_crash_routes
from atlas.api.device_ws import CodingCallbacks, Heard, add_device_routes
from atlas.api.emergency_stop import add_emergency_stop_routes
from atlas.api.feedback_reports import add_feedback_report_routes
from atlas.api.live_sessions import LiveSessions
from atlas.api.mac_route_ws import MacRouteRelay, MacRouteTiming, add_mac_route
from atlas.api.recordings import RecordingProcessor, add_recording_routes
from atlas.api.screen_ws import add_screen_routes
from atlas.api.self_hosted_web import add_self_hosted_web_routes
from atlas.api.sign_ins import SignIns, add_sign_in_routes
from atlas.api.voice_ws import add_voice_routes
from atlas.connections.instant_sources import InstantSources
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_tunnel import TunnelOpener
from atlas.local_models import LocalModels
from atlas.release import release_build
from atlas.voice.chosen_speech import ChosenSpeech
from atlas.voice.stt import SpeechToText


def source_routes(app: FastAPI, using: Using, instant: InstantSources | None) -> None:
    linear_events.add_routes(app, using.database, using.clock)
    github_events.add_routes(app, using.database, using.clock)
    slack_events.add_routes(
        app,
        using.database,
        using.clock,
        instant.membership_changed if instant else lambda _connection_id: None,
    )
    google = using.providers.get("google")
    google_events.add_routes(app, using.database, using.clock, google.http if google else None)
    graph_events.add_routes(app, using.database, using.clock)
    custom_webhook_events.add_routes(app, using.database, using.clock)
    messaging_callbacks.add_routes(app, using.database, using.clock)
    pagerduty_events.add_routes(app, using.database, using.clock)


def http_routes(
    app: FastAPI,
    using: Using,
    speech_to_text: SpeechToText | None,
    recordings: RecordingProcessor,
    devices: Devices,
    heard: Heard,
    sign_ins: SignIns,
    loops: BackgroundLoops,
    local_models: LocalModels,
    stop_live_runs: Callable[[], int] = lambda: 0,
    sessions: LiveSessions | None = None,
) -> None:
    app.get("/client/compatibility")(compatibility)
    add_desktop_crash_routes(app, using.clock)
    add_debug_report_routes(app, using.database, using.clock)
    add_feedback_report_routes(app, using.database, using.clock)
    add_emergency_stop_routes(app, using.database, using.clock, stop_live_runs)
    app.get("/health")(_health(loops))
    voice = speech_to_text or ChosenSpeech(local_models, using.clock, using.database)
    add_voice_routes(app, voice, using.clock)
    add_recording_routes(app, recordings)
    progress = (
        mac_coding_jobs.progress_with(devices, coding_job_cards.progress_publisher(sessions))
        if sessions is not None
        else None
    )
    add_device_routes(
        app,
        devices,
        heard=heard,
        coding=CodingCallbacks(
            ended=mac_coding_jobs.ended_with(devices),
            progress=progress,
        ),
    )
    add_sign_in_routes(app, sign_ins)
    add_self_hosted_web_routes(app)
    add_screen_routes(app, using.cloud_computer)
    sockets = OpenSockets()
    add_sign_out_route(app, sockets)
    app.add_middleware(RequireDesktopVersion)
    app.add_middleware(RequireProfileToken, sockets=sockets)
    app.add_middleware(AnswerHeaders)


def mac_route(
    app: FastAPI,
    open_tunnel: TunnelOpener | None,
    cloud_computer: CloudComputer | None,
    devices: Devices,
    timing: MacRouteTiming | None,
) -> None:
    """A Mac's traffic line, whose tunnel attaches whenever the cloud computer wakes for work; the
    cloud computer's updates name the route it makes, and say browsing fell back to the cloud
    while the Mac route is switched on but no Mac's line is open."""
    if cloud_computer is None:
        add_mac_route(app, MacRouteRelay(open_tunnel, timing))
        return
    updates = cloud_computer.updates
    relay = MacRouteRelay(open_tunnel, timing, updates.rerouted)
    cloud_computer.wake_recovery.when_woken(relay.woken)
    updates.mac_away = lambda: not relay.carrying and devices.mac_route_on()
    add_mac_route(app, relay)


def _health(loops: BackgroundLoops) -> Callable[[], Awaitable[Health]]:
    computer = _computer_name()

    async def health() -> Health:
        each = loops.health()
        return Health(
            ok=all(loop.state == "running" for loop in each),
            version=__version__,
            build=release_build(),
            loops=each,
            computer=computer,
        )

    return health


def _computer_name() -> str:
    if sys.platform == "darwin":
        try:
            named = subprocess.run(
                ["/usr/sbin/scutil", "--get", "ComputerName"],
                capture_output=True,
                text=True,
                timeout=5,
                env=paths.program_environment(),
                check=False,
            ).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            named = ""
        if named:
            return named
    return socket.gethostname().removesuffix(".local")
