"""The download page: Atlas for Mac to anyone, its always-newest installer, and the one line a
developer installs Atlas with."""

import html
import re
from pathlib import Path

from scripts.user_facing_words import INTERNALS
from tests.gateway.servers import Server

INSTALLER_ROOT = Path(__file__).parents[2] / "scripts"
INSTALLER_FILES = (
    INSTALLER_ROOT / "install.sh",
    INSTALLER_ROOT / "install-unix/main.sh",
    INSTALLER_ROOT / "install-unix/app.sh",
    INSTALLER_ROOT / "install-unix/code.sh",
)


def _installer_says(pattern: str) -> str:
    for path in INSTALLER_FILES:
        found = re.search(pattern, path.read_text(), re.MULTILINE)
        if found is not None:
            return found.group(1)
    raise AssertionError(f"{pattern!r} not found in installer scripts")


def _words(page: str) -> str:
    """What a person reads: the page's text, without its style and script."""
    shown = re.sub(r"<(style|script)\b.*?</\1>", "", page, flags=re.DOTALL)
    return html.unescape(re.sub(r"<[^>]+>", " ", shown))


def test_anyone_gets_the_one_mac_apps_newest_installer(server: Server) -> None:
    server.downloads = "https://downloads.esoteria.ai/atlas"

    page = server.website().get("/download")

    assert page.status_code == 200
    # The address the installer itself fetches the app from.
    dmg = _installer_says(r"^MAC_APP_URL=(\S+)$")
    assert dmg == "https://downloads.esoteria.ai/atlas/stable/darwin/universal/Atlas-latest.dmg"
    assert f"<a class='button primary' href='{dmg}' download>Download for Mac</a>" in page.text


def test_the_page_says_what_happens_next_and_what_a_person_needs(server: Server) -> None:
    server.downloads = "https://downloads.esoteria.ai/atlas"

    words = " ".join(_words(server.website().get("/download").text).split())

    assert "What happens next" in words
    assert "drag Atlas to Applications" in words
    assert "or skip to run it free on your Mac" in words
    assert "sets itself up in about a minute" in words
    assert "choose your Claude or ChatGPT plan, or an AI key" in words
    assert "What you need" in words
    assert "A Mac with Apple silicon or Intel, on macOS 13 or later." in words
    assert "use Atlas in your browser" in words


def test_a_developer_gets_the_installers_one_line_with_a_copy_button(server: Server) -> None:
    server.downloads = "https://downloads.esoteria.ai/atlas"

    page = server.website().get("/download").text

    line = _installer_says(r"^#   (curl -fsSL \S+ \| bash)$")
    assert f"<code id='install-line'>{html.escape(line)}</code>" in page
    assert "<button type='button' class='copy' data-copies='install-line'" in page
    # The code it links is where the installer gets Atlas from.
    assert f"href='{_installer_says(r'^DEFAULT_SOURCE=(\S+)$')}'" in page


def test_the_page_names_the_licence_and_whose_the_name_is(server: Server) -> None:
    words = " ".join(_words(server.website().get("/download").text).split())

    assert "open source under the Apache 2.0 licence" in words
    assert "The Atlas name and logo are Esoteria's." in words


def test_its_words_name_none_of_the_servers_insides(server: Server) -> None:
    server.downloads = "https://downloads.esoteria.ai/atlas"

    assert INTERNALS.search(_words(server.website().get("/download").text)) is None


def test_before_a_release_the_page_says_so_and_still_gives_the_line(server: Server) -> None:
    page = server.website().get("/download")

    assert "The Mac app isn't published yet." in page.text
    assert "href='/sign-in'" in page.text
    assert "Download for Mac" not in page.text
    assert "<code id='install-line'>" in page.text
