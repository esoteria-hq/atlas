"""browser.health: a Self-hosted Atlas whose own Chrome can't start says so on the health line,
why and how to fix it, whether its install couldn't start Chrome or a page was later refused for it
(HTTP 424), and stops saying it by itself once Chrome starts."""

import anyio
import pytest

from atlas.browsing_place import INSTALL_LINE
from atlas.cli import main
from atlas.integrations.cloud_computer import Asker, CloudComputerError
from atlas.integrations.cloud_computer_types import Page
from tests.api.cloud_computers import name_atlas_chrome, name_cloud_computer
from tests.api.page_change_cases import app_options as app_options
from tests.api.page_change_cases import named_since
from tests.api.rpc import Rpc
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.waits import until

NOTHING = {"why": None, "fix": None, "command": None}
APPARMOR = "AppArmor blocks its Chrome"
INSTALL_GOOGLE_CHROME = "Install Google Chrome, then run Atlas's install command again."
GOOGLE_CHROME_COMMAND = "sudo apt install -y ./google-chrome-stable_current_amd64.deb"
REFUSED = (
    "Atlas's Chrome can't start on this computer, so Atlas can't browse the web here. Running"
    " Atlas's install command again starts its Chrome once and says what to fix."
)


def _health(rpc: Rpc) -> dict[str, str | None]:
    said = rpc.call("browser.health")
    return {key: said[key] for key in NOTHING}


def _cant_start() -> None:
    main(
        [
            "chrome",
            "cant-start",
            "--why",
            APPARMOR,
            "--fix",
            INSTALL_GOOGLE_CHROME,
            "--run",
            GOOGLE_CHROME_COMMAND,
        ]
    )


def test_an_install_whose_chrome_cant_start_says_why_until_its_chrome_is_set_up(rpc: Rpc) -> None:
    rpc.event()
    assert _health(rpc) == NOTHING

    _cant_start()

    assert until(named_since(rpc, "browser")), "the installer saying it names the page"
    assert _health(rpc) == {
        "why": APPARMOR,
        "fix": INSTALL_GOOGLE_CHROME,
        "command": GOOGLE_CHROME_COMMAND,
    }

    main(["chrome", "set-up", "--port", "8791"])

    assert until(named_since(rpc, "browser")), "Chrome set up again names it again"
    assert _health(rpc) == NOTHING


def test_a_reason_with_no_command_of_its_own_gives_atlas_install_command(rpc: Rpc) -> None:
    main(
        ["chrome", "cant-start", "--why", "Chrome said: libnss3.so is missing", "--fix", "Fix it."]
    )

    assert rpc.call("browser.health")["command"] == INSTALL_LINE


def test_a_cloud_computer_browses_whatever_atlas_chrome_said(rpc: Rpc) -> None:
    _cant_start()
    name_cloud_computer()

    assert _health(rpc) == NOTHING


def test_malformed_cant_start_json_does_not_break_browser_health(rpc: Rpc) -> None:
    from atlas import paths

    cant = paths.atlas_chrome_dir() / "cant-start.json"
    cant.parent.mkdir(parents=True, exist_ok=True)
    cant.write_text('{"incomplete": true}')

    assert _health(rpc) == NOTHING


async def _open(fake: FakeCloudComputer) -> Page:
    computer = fake.client()
    try:
        return await computer.navigate("https://example.com/", Asker("session", "chat", "task", 2))
    finally:
        await computer.aclose()


@pytest.mark.parametrize(
    ("platform", "fix"),
    [
        (
            "linux",
            "Run Atlas's install command again: it sets up Atlas's Chrome again, starts it once"
            " and says what to fix.",
        ),
        ("darwin", "Run Atlas's install command again: it sets up Atlas's Chrome again."),
    ],
)
def test_a_page_refused_because_chrome_cant_start_says_so_until_a_page_opens(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch, platform: str, fix: str
) -> None:
    monkeypatch.setattr("sys.platform", platform)
    name_atlas_chrome()
    fake = FakeCloudComputer()
    fake.page("https://example.com/", title="Example Domain", snapshot="[1]<a />")
    fake.refuse_next("/browser/navigate", 424, REFUSED)

    with pytest.raises(CloudComputerError, match="can't start on this computer"):
        anyio.run(_open, fake)

    assert _health(rpc) == {
        "why": "its Chrome stopped starting",
        "fix": fix,
        "command": INSTALL_LINE,
    }

    assert anyio.run(_open, fake).title == "Example Domain"
    assert _health(rpc) == NOTHING
