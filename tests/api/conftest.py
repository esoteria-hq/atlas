"""The real engine on a fake model, the fake providers (`tests/fakes/provider_fixtures.py`,
`fake_providers`), Tavily and Blitz on the server's keys, cloud computer and movable time; public
sockets and sign-in callbacks are the test boundary."""

import asyncio
import json
import traceback
from collections.abc import Iterator, Sequence
from contextvars import ContextVar
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas import config, config_profile
from atlas.api.app import create_app
from atlas.harness import claude_turns, codex_app_server
from atlas.harness.agent import Clock, utc_now
from atlas.integrations import plain_pages
from atlas.integrations import weather as weather_api
from atlas.integrations.providers import Provider, Providers
from atlas.skills import catalog, first_scan
from atlas.voice.meeting_stt import MeetingTranscript
from tests.api.corrections_while_held import Handed
from tests.api.loop_passes import wait_out
from tests.api.rep_client import browser_beside, rep_client
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_claude import FakeClaude, claude_program, reviewing
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_codex import FakeCodex, codex_program
from tests.fakes.fake_codex import reviewing as codex_reviewing
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.fakes.fake_perplexity import FakePerplexity
from tests.fakes.fake_tavily import FakeTavily
from tests.fakes.reviewer import allowed
from tests.fakes.side_calls import is_vision_call


@pytest.fixture(autouse=True)
def no_plain_web(monkeypatch: pytest.MonkeyPatch) -> None:
    """The engine's own page requests reach no web: every site answers 503, so its robots.txt
    keeps Atlas out and a page goes to the browser, unless a test serves its own
    (`tests/api/test_ws_web_plain_pages.py`)."""
    monkeypatch.setattr(
        plain_pages, "transport", lambda: httpx.MockTransport(lambda _: httpx.Response(503))
    )
    monkeypatch.setattr(plain_pages, "_robots", {})
    monkeypatch.setattr(
        weather_api, "transport", lambda: httpx.MockTransport(lambda _: httpx.Response(503))
    )
    weather_api.clear_cache()


@pytest.fixture(autouse=True)
def skills_wait_for_their_first_scan(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Fails a test whose engine reads the skills on its event loop without waiting for their
    first scan (`first_scan.done`): on a new profile that read would freeze every window. A /ws
    method that does it doesn't belong in `ANSWERED_DURING_THE_SCAN`. A read by the test itself
    doesn't count."""
    waited = ContextVar("waited", default=False)
    done, listed = first_scan.done, catalog._root_listed  # pyright: ignore[reportPrivateUsage] - every read of the skills goes through it
    unwaited: list[str] = []

    async def noted_done() -> None:
        await done()
        waited.set(True)

    def noted_listed(origin: str, root: Path) -> list[catalog.Skill]:
        if origin == "bundled" and not waited.get() and _on_an_event_loop():
            stack = traceback.extract_stack()[:-1]
            if not any("tests" in Path(frame.filename).parts for frame in stack):
                unwaited.append("".join(traceback.format_list(stack[-25:])))
        return listed(origin, root)

    monkeypatch.setattr(first_scan, "done", noted_done)
    monkeypatch.setattr(catalog, "_root_listed", noted_listed)
    yield
    assert not unwaited, unwaited[0]


def _on_an_event_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


@pytest.fixture
def pages_look_fine(fake_openai: FakeOpenAI) -> None:
    """Every look at a made file's pages passes, unless the test scripts its own answer: a file
    whose look couldn't run is unfinished and never goes to the user's drive."""
    fake_openai.fallback_reply(
        '{"passed": true, "reason": "Readable, nothing clipped."}', when=is_vision_call
    )


@pytest.fixture
def fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeClaude]:
    """The profile on the user's Claude subscription (`model: claude-subscription`), its turns and
    the calls beside them played by the fake Agent SDK client, with the user's own Claude Code on
    the engine's PATH. Unscripted, Auto Review allows every action, as on a key."""
    monkeypatch.setenv("PATH", f"{claude_program(tmp_path / 'bin').parent}:/usr/bin:/bin")
    config.save_line("model", "claude-subscription")
    fake = FakeClaude()
    fake.fallback(json.dumps(allowed().arguments), when=reviewing)
    claude_turns.use_client(fake.connect)
    yield fake
    claude_turns.use_client(None)


@pytest.fixture
def fake_codex(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeCodex]:
    """The profile on the user's ChatGPT subscription (`model: chatgpt-subscription`), its turns
    and the calls beside them played by the fake app-server, with the user's own Codex on the
    engine's PATH. Unscripted, Auto Review allows every action, as on a key."""
    monkeypatch.setenv("PATH", f"{codex_program(tmp_path / 'bin').parent}:/usr/bin:/bin")
    config.save_line("model", "chatgpt-subscription")
    fake = FakeCodex()
    fake.fallback(json.dumps(allowed().arguments), when=codex_reviewing)
    codex_app_server.use_server(fake.start)
    yield fake
    codex_app_server.use_server(None)


@pytest.fixture
def linear_clock() -> Clock:
    """The Linear engine's clock (`test_ws_linear.client`): the wall clock, unless a test module
    gives it the movable `clock`."""
    return utc_now


@pytest.fixture
def handed(monkeypatch: pytest.MonkeyPatch) -> Handed:
    """Counts the messages handed to a run going (`RunControl.correct`): a message sent while a
    model call is held is taken only once that call finishes
    (`tests/api/corrections_while_held.py`)."""
    from atlas.harness import control

    counted = Handed()
    original = control.RunControl.correct

    def correct(self: control.RunControl, *args: object, **kwargs: object) -> control.Correction:
        made = original(self, *args, **kwargs)  # pyright: ignore[reportArgumentType] - the stand-in passes correct's own arguments through
        counted.note()
        return made

    monkeypatch.setattr(control.RunControl, "correct", correct)
    return counted


@pytest.fixture
def streaming_chat(monkeypatch: pytest.MonkeyPatch) -> None:
    """A chat offered no SendToUser
    (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md)."""
    from atlas.tools import discovery, toolsets

    chat = tuple(name for name in toolsets.TOOLSETS["chat"] if name not in toolsets.TALKS_IN_CHAT)
    monkeypatch.setitem(toolsets.TOOLSETS, "chat", chat)
    before_v2 = {
        toolsets.REQUEST_USER_FORM,
        "FillVaultLogin",
        "UsePasswordManager",
        "EnterSignInCode",
        "AskToConnect",
        "UpdateOpenItems",
        "UpdateStandingChecks",
        "UpdateSkill",
        "UpdateBriefNotes",
        "UpdateRoutine",
        "ReadRoutineSource",
        toolsets.RULE_PROPOSE,
    }
    monkeypatch.setattr(discovery, "CHAT_ALWAYS_SENT", discovery.CORE | before_v2)


@pytest.fixture
def helpers_hand_over(monkeypatch: pytest.MonkeyPatch) -> None:
    """A helper that hands the user the screen itself
    (docs/adr/2026-11-19-the-chat-hands-the-user-the-screen.md)."""
    from dataclasses import replace

    from atlas.tools import registry, toolsets
    from atlas.tools.subagent_types import BackgroundType, Manifest, SubagentType

    given = registry.subagent_manifest

    def manifest(
        subagent_type: SubagentType | BackgroundType, *, readonly: bool = False
    ) -> Manifest:
        found = given(subagent_type, readonly=readonly)
        if subagent_type != "computerUse":
            return found
        return replace(found, gives=found.gives | {toolsets.BROWSER_ASK_USER})

    monkeypatch.setattr(registry, "subagent_manifest", manifest)


@pytest.fixture
def fake_cloud_computer() -> FakeCloudComputer:
    """The user's cloud computer. The engine is always given it; chat offers its tools only once
    the profile names it (`tests.api.cloud_computers.name_cloud_computer`)."""
    return FakeCloudComputer()


@pytest.fixture
def fake_tavily() -> FakeTavily:
    """Tavily. The engine is always given it; chat offers the web tools only once the key file
    holds a Tavily key (`TAVILY_API_KEY`, as `tests/api/test_ws_web.py` sets it)."""
    return FakeTavily()


@pytest.fixture
def fake_perplexity() -> FakePerplexity:
    """Perplexity's monitors, which a routine's web watch reads through. The engine is given them
    unless a test sets `perplexity_set_up` false (`pytest.mark.parametrize`), as a server with no
    Perplexity key isn't."""
    return FakePerplexity()


@pytest.fixture
def perplexity_set_up() -> bool:
    return True


class Waits(list[float]):
    """Each wait Atlas made before trying a busy provider again, in seconds; no test sleeps, and a
    wait moves the clock on as long. With `hold` set, a wait lasts until the test releases it (or
    Atlas stops waiting, and then the clock stays)."""

    def __init__(self) -> None:
        super().__init__()
        self.hold: Hold | None = None


@pytest.fixture
def waits() -> Waits:
    return Waits()


@pytest.fixture
def linear_options() -> dict[str, Any]:
    """More of `create_app`'s keywords for the Linear engine (`test_ws_linear.client`)."""
    return {}


@pytest.fixture
def app_options() -> dict[str, Any]:
    """More of `create_app`'s keywords; brief tests opt into automatic execution."""
    return {"run_briefs": False}


@pytest.fixture
def learns_your_voice() -> bool:
    """Whether the engine learns the user's voice: only where a test module overrides this, as
    learning reads the user's mail, which other tests count."""
    return False


class FakeMeetingTranscriber:
    def __init__(self) -> None:
        self.calls: list[bytes] = []
        self.asides: list[list[dict[str, Any]]] = []
        self.keyterms: list[list[str]] = []
        self.failing = False
        self.turns: list[dict[str, Any]] = [
            {"at_sec": 12.5, "speaker": "Speaker 1", "text": "Send the quote on Friday."}
        ]
        self.speaker_bleed = False

    async def transcribe(
        self,
        audio: Path,
        speakers: list[dict[str, Any]],
        asides: list[dict[str, Any]],
        *,
        keyterms: Sequence[str] = (),
    ) -> MeetingTranscript:
        self.calls.append(await asyncio.to_thread(audio.read_bytes))
        self.asides.append(asides)
        self.keyterms.append(list(keyterms))
        if self.failing:
            raise ValueError("temporary outage")
        return MeetingTranscript(self.turns, speaker_bleed=self.speaker_bleed)


@pytest.fixture
def meeting_transcriber() -> FakeMeetingTranscriber:
    return FakeMeetingTranscriber()


@pytest.fixture
def client(
    fake_openai: FakeOpenAI,
    fake_providers: dict[str, Provider],
    fake_cloud_computer: FakeCloudComputer,
    fake_tavily: FakeTavily,
    fake_perplexity: FakePerplexity,
    perplexity_set_up: bool,
    clock: MovableClock,
    waits: Waits,
    learns_your_voice: bool,
    meeting_transcriber: FakeMeetingTranscriber,
    app_options: dict[str, Any],
) -> Iterator[TestClient]:

    async def wait(seconds: float) -> None:
        waits.append(seconds)
        if waits.hold is not None:
            await waits.hold.reach()
        await wait_out(clock, seconds)

    providers = Providers(
        *fake_providers.values(),
        wait=wait,
        web_monitors=fake_perplexity.client() if perplexity_set_up else None,
    )
    options: dict[str, Any] = {"run_briefs": False, "restart_within": 0, **app_options}
    app = create_app(
        openai=fake_openai.client(),
        clock=clock,
        providers=providers,
        cloud_computer=fake_cloud_computer.client(),
        learn_your_voice=learns_your_voice,
        web=fake_tavily.client(clock),
        meeting_transcriber=meeting_transcriber,
        **options,
    )
    with rep_client(app) as client:
        yield client


@pytest.fixture
def browser(client: TestClient) -> Iterator[TestClient]:
    """A token-free browser on the engine's event loop, as real HTTP and sockets share it."""
    with browser_beside(client) as browser:
        yield browser


@pytest.fixture
def rpc(client: TestClient) -> Iterator[Rpc]:
    with client.websocket_connect("/ws") as socket:
        yield Rpc(socket)


CADDY = {"x-forwarded-host": "atlas.example", "x-forwarded-proto": "https"}


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> None:
    """A profile the gateway serves, as on Esoteria's server: the only kind that opens shares."""
    monkeypatch.setattr(config_profile, "_served_as", "dana")


@pytest.fixture
def hosted_rpc(client: TestClient) -> Iterator[Rpc]:
    """A hosted profile's socket, reached through the gateway at the server's public address."""
    with client.websocket_connect("/ws", headers=CADDY) as socket:
        yield Rpc(socket)


@pytest.fixture
def owned_campaign(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_instantly: FakeInstantly
) -> tuple[str, str]:
    from tests.api.owned_campaign import make_owned_campaign

    return make_owned_campaign(rpc, fake_openai, fake_instantly)
