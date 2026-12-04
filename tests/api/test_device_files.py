"""The rep's files through their Mac (mac_files): the engine asks through Devices over the device
line, and the pretend Mac answers files.changed, files.present and files.fetch from its folders."""

import base64
from collections.abc import Iterator
from dataclasses import dataclass
from functools import partial
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from atlas.api.device_ws import add_device_routes
from atlas.devices.devices import Devices, NotAnswered, Refused
from atlas.store import db
from tests.api.fake_mac import mac_on_the_line
from tests.api.fake_mac_files import MacFolders

type Json = dict[str, Any]

# 2026-10-09 15:00 UTC.
T = 1_791_558_000.0
# SHA-256 of b"hello".
HELLO = "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"
ICLOUD = "~/Library/Mobile Documents/com~apple~CloudDocs"
# What files.changed lists at most, by the spec's defaults.
LIMITS = {"most_bytes": 20 * 1024 * 1024, "most_pages": 250}


@dataclass(frozen=True)
class Engine:
    """The engine's end of the device line: its Devices, and a client to open lines to it."""

    client: TestClient
    devices: Devices

    def ask(self, method: str, params: Json) -> Json:
        """What the Mac with Files switched on answered; raises what Devices.ask raises."""
        assert self.client.portal is not None
        answered = self.client.portal.call(
            partial(self.devices.ask, "mac_files", method, params, within_s=5)
        )
        return answered.result


@pytest.fixture
def engine() -> Iterator[Engine]:
    database = db.connect()
    devices = Devices(database)
    app = FastAPI()
    add_device_routes(app, devices)
    with TestClient(app) as client:
        yield Engine(client, devices)
    database.close()


def test_with_files_switched_on_for_no_mac_atlas_says_where_to_switch_them_on(
    engine: Engine,
) -> None:
    with pytest.raises(NotAnswered) as refused:
        engine.ask("files.changed", {"since": None, "before": None, "cursor": None, **LIMITS})

    assert str(refused.value) == (
        "Files isn't switched on for any of the user's computers. They can switch it on in Atlas"
        " on their computer: Connectors, Add an app, the Files tile."
    )


def test_an_ask_whose_params_are_another_methods_never_reaches_the_mac(engine: Engine) -> None:
    with mac_on_the_line(engine.client, "mac_files") as mac:
        with pytest.raises(ValidationError):
            engine.ask("files.fetch", {"files": []})

        assert mac.asks_nothing_for(0.5)


def test_the_mac_lists_files_changed_in_a_window_newest_first_a_page_at_a_time(
    engine: Engine,
) -> None:
    folders = MacFolders(page_size=2)
    folders.add("~/Downloads/notes.md", b"notes", changed=T + 10)
    folders.add("~/Documents/Acme_orgchart.pdf", b"hello", changed=T + 30, pages=3)
    folders.add("~/Downloads/before.txt", b"old", changed=T - 1)
    folders.add("~/Desktop/partners.xlsx", b"partners", changed=T + 20)
    folders.add("~/Desktop/after.txt", b"new", changed=T + 60)

    window = {"since": T, "before": T + 60}
    with mac_on_the_line(engine.client, "mac_files") as mac, mac.serving(folders):
        first = engine.ask("files.changed", {**window, "cursor": None, **LIMITS})
        second = engine.ask("files.changed", {**window, "cursor": first["cursor"], **LIMITS})

    assert first["files"][0] == {
        "path": "~/Documents/Acme_orgchart.pdf",
        "size": 5,
        "changed": T + 30,
        "pages": 3,
        "fingerprint": HELLO,
    }
    assert [f["path"] for f in first["files"]] == [
        "~/Documents/Acme_orgchart.pdf",
        "~/Desktop/partners.xlsx",
    ]
    assert first["files"][1]["pages"] is None
    assert [f["path"] for f in second["files"]] == ["~/Downloads/notes.md"]
    assert second["cursor"] is None


def test_the_mac_lists_only_files_that_pass_filter_one(engine: Engine) -> None:
    folders = MacFolders()
    for path in (
        "~/Documents/Acme_orgchart.pdf",
        f"{ICLOUD}/Northwind/partners.csv",
        "~/Documents/atlas/.git/HEAD",
        "~/Documents/atlas/docs/plan.md",
        "~/Documents/site/node_modules/pkg/README.md",
        "~/Documents/.private/plan.md",
        "~/Desktop/.Acme.pdf",
        "~/Desktop/~$Q3 deck.pptx",
        "~/Downloads/Tool.app/Contents/Resources/help.pdf",
        "~/Desktop/photo.jpg",
        "~/Pictures/deck.pdf",
        "~/Downloads/partners.xlsx",
    ):
        folders.add(path, b"hello", changed=T)
    folders.add("~/Documents/scan.pdf", b"x" * (20 * 1024 * 1024 + 1), changed=T)
    folders.add("~/Documents/manual.pdf", b"x", changed=T, pages=400)
    folders.add(f"{ICLOUD}/deck.pptx", b"x", changed=T, downloaded=False)
    folders.switch_off("downloads")

    with mac_on_the_line(engine.client, "mac_files") as mac, mac.serving(folders):
        listed = engine.ask(
            "files.changed", {"since": None, "before": None, "cursor": None, **LIMITS}
        )

    assert sorted(f["path"] for f in listed["files"]) == [
        "~/Documents/Acme_orgchart.pdf",
        f"{ICLOUD}/Northwind/partners.csv",
    ]


def test_a_file_over_1_mib_comes_a_chunk_at_a_time_until_the_end(engine: Engine) -> None:
    deck = bytes(range(256)) * 10_000
    folders = MacFolders()
    folders.add("~/Documents/deck.pptx", deck, changed=T)
    fingerprint = folders.fingerprint("~/Documents/deck.pptx")

    fetched: list[Json] = []
    received = b""
    with mac_on_the_line(engine.client, "mac_files") as mac, mac.serving(folders):
        while not fetched or not fetched[-1]["end"]:
            params = {"path": "~/Documents/deck.pptx", "fingerprint": fingerprint}
            fetched.append(engine.ask("files.fetch", {**params, "offset": len(received)}))
            received += base64.b64decode(fetched[-1]["data"])

    assert received == deck
    assert [len(base64.b64decode(f["data"])) for f in fetched] == [1_048_576, 1_048_576, 462_848]
    assert [f["size"] for f in fetched] == [2_560_000] * 3
    assert [method for method, _ in folders.asked] == ["files.fetch"] * 3


def test_a_file_changed_since_it_was_listed_is_refused(engine: Engine) -> None:
    folders = MacFolders()
    folders.add("~/Desktop/partners.xlsx", b"hello", changed=T)

    with mac_on_the_line(engine.client, "mac_files") as mac, mac.serving(folders):
        listed = engine.ask(
            "files.changed", {"since": None, "before": None, "cursor": None, **LIMITS}
        )
        folders.change("~/Desktop/partners.xlsx", b"hello, Northwind", changed=T + 60)
        with pytest.raises(Refused) as refused:
            engine.ask(
                "files.fetch",
                {"path": "~/Desktop/partners.xlsx", "fingerprint": HELLO, "offset": 0},
            )

    assert listed["files"][0]["fingerprint"] == HELLO
    assert refused.value.code == "changed"


def test_a_file_gone_kept_only_in_icloud_or_in_a_folder_switched_off_is_refused(
    engine: Engine,
) -> None:
    folders = MacFolders()
    folders.add(f"{ICLOUD}/deck.pptx", b"hello", changed=T, downloaded=False)
    folders.add("~/Downloads/partners.csv", b"hello", changed=T)
    folders.switch_off("downloads")

    codes: list[str] = []
    with mac_on_the_line(engine.client, "mac_files") as mac, mac.serving(folders):
        for path in ("~/Desktop/gone.pdf", f"{ICLOUD}/deck.pptx", "~/Downloads/partners.csv"):
            with pytest.raises(Refused) as refused:
                engine.ask("files.fetch", {"path": path, "fingerprint": HELLO, "offset": 0})
            codes.append(refused.value.code)

    assert codes == ["not_found", "not_downloaded", "switched_off"]


def listed(folders: MacFolders, *paths: str) -> list[Json]:
    """The files as files.changed listed them, for files.present."""
    return [
        {"path": p, "size": len(folders.files[p].data), "fingerprint": folders.fingerprint(p)}
        for p in paths
    ]


def test_the_mac_says_whether_each_file_is_here_moved_or_gone(engine: Engine) -> None:
    folders = MacFolders()
    folders.add("~/Documents/Acme_orgchart.pdf", b"org chart", changed=T)
    folders.add("~/Desktop/Q3 deck.pptx", b"the Q3 deck", changed=T)
    folders.add("~/Downloads/old deck.pptx", b"an old deck", changed=T)
    asked = listed(folders, *folders.files)
    folders.move("~/Desktop/Q3 deck.pptx", "~/Documents/Decks/Northwind Q3.pptx")
    folders.delete("~/Downloads/old deck.pptx")

    with mac_on_the_line(engine.client, "mac_files") as mac, mac.serving(folders):
        present = engine.ask("files.present", {"files": asked})

    assert present["files"] == [
        {"path": "~/Documents/Acme_orgchart.pdf", "place": "here", "moved_to": None},
        {
            "path": "~/Desktop/Q3 deck.pptx",
            "place": "moved",
            "moved_to": "~/Documents/Decks/Northwind Q3.pptx",
        },
        {"path": "~/Downloads/old deck.pptx", "place": "gone", "moved_to": None},
    ]


def test_a_file_moved_where_atlas_doesnt_look_or_only_alike_in_size_is_gone(
    engine: Engine,
) -> None:
    folders = MacFolders()
    folders.add("~/Desktop/plan.md", b"the plan", changed=T)
    folders.add("~/Desktop/notes.md", b"my notes", changed=T)
    asked = listed(folders, "~/Desktop/plan.md", "~/Desktop/notes.md")
    folders.move("~/Desktop/plan.md", "~/Documents/atlas/plan.md")
    folders.add("~/Documents/atlas/.git/HEAD", b"ref", changed=T)
    folders.delete("~/Desktop/notes.md")
    folders.add("~/Documents/notes.md", b"my lists", changed=T)

    with mac_on_the_line(engine.client, "mac_files") as mac, mac.serving(folders):
        present = engine.ask("files.present", {"files": asked})

    assert [f["place"] for f in present["files"]] == ["gone", "gone"]
