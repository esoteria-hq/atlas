"""Sharing a file Atlas made (.scratch/files-and-documents/issues/20): private until the user
shares it, with named people (whom the website's sign-in proves, the gateway naming them in
`x-atlas-viewer`) or as a link that ends; every share listed with Revoke, which stops it at once.
Atlas itself shares only on the user's yes on its card. A Canvas shares the same way, its page
showing its newest version sealed (21)."""

import shutil
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config_profile, paths
from tests.api.conftest import CADDY
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.test_ws_canvases import PIPELINE
from tests.api.tool_runs import run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI

NOTES: dict[str, Any] = {"name": "Acme notes.docx", "blocks": [{"text": "Acme renews at 48,000."}]}


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> None:
    """A profile the gateway serves, as the server's `atlas serve --profile` names it."""
    monkeypatch.setattr(config_profile, "_served_as", "dana")


@pytest.fixture
def rpc(hosted_rpc: Rpc) -> Rpc:
    """Shares are made where others can reach Atlas: on a hosted profile, through the gateway."""
    return hosted_rpc


def made(fake_openai: FakeOpenAI, rpc: Rpc) -> str:
    return run_tool(fake_openai, rpc, "WriteDocument", NOTES).result["file"]["id"]


def path_of(url: str) -> str:
    return url[url.index("/shared/") :]


def test_a_new_file_has_no_shares(fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient) -> None:
    file_id = made(fake_openai, rpc)

    assert rpc.call("share.list", {"file_id": file_id}) == {"shares": [], "reachable": True}
    assert browser.get("/shared/x.y").status_code == 404


def test_a_self_hosted_atlas_hands_out_no_link_nobody_else_can_open(
    fake_openai: FakeOpenAI, rpc: Rpc, client: TestClient
) -> None:
    # A self-hosted Atlas's app reaches its engine at its own computer's address, which no proxy
    # names: a link there would be 127.0.0.1's, and its last part would carry the login name.
    file_id = made(fake_openai, rpc)
    earlier = rpc.call("share.create", {"file_id": file_id, "expires_in_days": 7})["share"]

    with client.websocket_connect("/ws") as socket:
        direct = Rpc(socket)
        for how in ({"expires_in_days": 7}, {"people": ["dana@acme.com"]}):
            with pytest.raises(RpcError) as refused:
                direct.call("share.create", {"file_id": file_id, **how})
            assert refused.value.message == "Links need Atlas to be reachable from the internet."
        listed = direct.call("share.list", {"file_id": file_id})

    assert listed == {"shares": [], "reachable": False}
    assert earlier["url"].startswith(f"https://{CADDY['x-forwarded-host']}/shared/")
    assert [s["id"] for s in rpc.call("share.list", {"file_id": file_id})["shares"]] == [
        earlier["id"]
    ]


def test_a_share_with_named_people_opens_only_for_them_signed_in(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient
) -> None:
    file_id = made(fake_openai, rpc)

    share = rpc.call("share.create", {"file_id": file_id, "people": ["dana@acme.com"]})["share"]
    page = path_of(share["url"])

    assert (share["kind"], share["people"], share["expires_at"]) == (
        "people",
        ["dana@acme.com"],
        None,
    )
    nobody = browser.get(page)
    assert nobody.status_code == 401 and "/sign-in?next=/shared/" in nobody.text
    other = browser.get(page, headers={"x-atlas-viewer": "sam@globex.com"})
    assert other.status_code == 403 and "sam@globex.com" in other.text
    opened = browser.get(page, headers={"x-atlas-viewer": "Dana@acme.com"})
    assert opened.status_code == 200 and "Acme notes.docx" in opened.text
    downloaded = browser.get(page + "?download=1", headers={"x-atlas-viewer": "dana@acme.com"})
    assert downloaded.status_code == 200 and downloaded.content[:2] == b"PK"
    assert "attachment" in downloaded.headers["content-disposition"]


def test_a_link_opens_for_anyone_until_it_ends(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, clock: MovableClock
) -> None:
    file_id = made(fake_openai, rpc)

    share = rpc.call("share.create", {"file_id": file_id, "expires_in_days": 7})["share"]
    page = path_of(share["url"])

    assert share["kind"] == "link"
    assert share["expires_at"] == share["created_at"] + 7 * 86_400
    assert browser.get(page).status_code == 200
    clock.now = clock.now + timedelta(days=7, seconds=1)
    assert browser.get(page).status_code == 404
    assert rpc.call("share.list", {"file_id": file_id}) == {"shares": [], "reachable": True}


def test_a_shared_file_gone_from_disk_answers_that_the_share_has_ended(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient
) -> None:
    file_id = made(fake_openai, rpc)
    share = rpc.call("share.create", {"file_id": file_id, "expires_in_days": 7})["share"]
    (paths.published_dir() / file_id).unlink()

    downloaded = browser.get(path_of(share["url"]) + "?download=1")

    assert downloaded.status_code == 404 and "This share has ended" in downloaded.text


def test_a_shared_file_downloads_as_its_kept_bytes_and_never_through_a_link(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient
) -> None:
    file_id = made(fake_openai, rpc)
    share = rpc.call("share.create", {"file_id": file_id, "expires_in_days": 7})["share"]
    kept = paths.published_dir() / file_id

    downloaded = browser.get(path_of(share["url"]) + "?download=1")

    assert downloaded.status_code == 200 and downloaded.content == kept.read_bytes()
    headers = downloaded.headers
    assert headers["content-length"] == str(kept.stat().st_size)
    assert headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    assert headers["content-disposition"] == "attachment; filename*=UTF-8''Acme%20notes.docx"
    assert headers["content-security-policy"].startswith("default-src 'none'")
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["cache-control"] == "no-store"

    elsewhere = kept.with_name("elsewhere")
    kept.rename(elsewhere)
    kept.symlink_to(elsewhere)
    linked = browser.get(path_of(share["url"]) + "?download=1")
    assert linked.status_code == 404 and "This share has ended" in linked.text


def test_a_link_that_never_ends_isn_t_made(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    file_id = made(fake_openai, rpc)

    with pytest.raises(RpcError) as refused:
        rpc.call("share.create", {"file_id": file_id})

    assert "never ends" in str(refused.value)


def test_revoke_stops_a_share_at_once_and_every_share_is_listed_until_then(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient
) -> None:
    file_id = made(fake_openai, rpc)
    link = rpc.call("share.create", {"file_id": file_id, "expires_in_days": 30})["share"]
    people = rpc.call("share.create", {"file_id": file_id, "people": ["dana@acme.com"]})["share"]

    listed = rpc.call("share.list", {"file_id": file_id})["shares"]
    assert [(s["id"], s["kind"]) for s in listed] == [
        (people["id"], "people"),
        (link["id"], "link"),
    ]

    assert rpc.call("share.revoke", {"id": link["id"]}) == {"revoked": True}

    assert browser.get(path_of(link["url"])).status_code == 404
    assert [s["id"] for s in rpc.call("share.list", {"file_id": file_id})["shares"]] == [
        people["id"]
    ]


def test_atlas_offers_the_file_itself_where_nobody_else_can_reach_atlas(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # A self-hosted Atlas: no gateway serves it, so a share's link would open for nobody else.
    file_id = made(fake_openai, rpc)

    asked = run_tool(
        fake_openai,
        rpc,
        "ShareFile",
        {"file_id": file_id, "file_name": "Acme notes.docx", "people": ["dana@acme.com"]},
    ).result

    assert "Links aren't available on this Atlas" in asked["error"]
    assert "DraftExternalMessage" in asked["error"] and "download" in asked["error"]
    assert rpc.call("approval.list")["cards"] == []
    assert rpc.call("share.list", {"file_id": file_id})["shares"] == []


@pytest.mark.usefixtures("served")
def test_atlas_shares_a_file_only_on_the_user_s_yes_on_its_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    file_id = made(fake_openai, rpc)

    asked = run_tool(
        fake_openai,
        rpc,
        "ShareFile",
        {"file_id": file_id, "file_name": "Acme notes.docx", "people": ["dana@acme.com"]},
    ).result

    assert asked["approval_id"] and "Nothing has changed yet" in asked["message"]
    assert rpc.call("share.list", {"file_id": file_id}) == {"shares": [], "reachable": True}
    [card] = rpc.call("approval.list")["cards"]
    assert card["kind"] == "tool.action"
    assert card["yes_word"] == "Allow"
    assert [(line["label"], line["value"]) for line in card["tool_action"]["lines"]] == [
        ("File", "Acme notes.docx"),
        ("With", "dana@acme.com"),
    ]
    rpc.settle_review_turns()
    fake_openai.reply("Shared with Dana.")
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] in {"sent", "done", "approved"}
    [share] = rpc.call("share.list", {"file_id": file_id})["shares"]
    assert share["people"] == ["dana@acme.com"]


@pytest.mark.skipif(shutil.which("node") is None, reason="Canvases compile with Node")
def test_a_shared_canvas_shows_its_newest_version_sealed_until_revoked(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime = tmp_path / "runtime.js"
    runtime.write_text("window.AtlasCanvas = { mount() {} }; // the kit")
    monkeypatch.setattr(paths, "canvas_runtime", lambda: runtime)
    canvas = run_tool(fake_openai, rpc, "WriteCanvas", {"contents": PIPELINE}).result

    share = rpc.call("share.create", {"file_id": canvas["file"]["id"], "people": ["dana@acme.com"]})
    page = path_of(share["share"]["url"])
    opened = browser.get(page, headers={"x-atlas-viewer": "dana@acme.com"})
    framed = {"x-atlas-viewer": "dana@acme.com", "sec-fetch-dest": "iframe"}
    drawn = browser.get(page + "?drawn=1", headers=framed)
    # Opened anywhere but in a frame, the sealed page could navigate its own window: a direct visit
    # gets the framing page instead.
    direct = browser.get(page + "?drawn=1", headers={"x-atlas-viewer": "dana@acme.com"})
    on_top = browser.get(
        page + "?drawn=1",
        headers={"x-atlas-viewer": "dana@acme.com", "sec-fetch-dest": "document"},
    )

    # The page frames the Canvas, so the Canvas can't take its viewer to another site.
    assert opened.status_code == 200 and "// the kit" not in opened.text
    assert f'<iframe src="{page}?drawn=1"' in opened.text
    outer = opened.headers["content-security-policy"]
    assert "default-src 'none'" in outer and "frame-src 'self'" in outer
    assert drawn.status_code == 200
    assert "// the kit" in drawn.text and "$168,000" in drawn.text
    policy = drawn.headers["content-security-policy"]
    assert "sandbox allow-scripts" in policy and "default-src 'none'" in policy
    assert "connect-src" not in policy and "allow-same-origin" not in policy
    assert "frame-ancestors 'self'" in policy
    assert direct.text == on_top.text == opened.text
    assert browser.get(page + "?drawn=1", headers={"sec-fetch-dest": "iframe"}).status_code == 401

    edited = run_tool(
        fake_openai,
        rpc,
        "EditCanvas",
        {"canvas_id": canvas["canvas_id"], "old_string": '"$168,000"', "new_string": '"$212,000"'},
    ).result
    again = browser.get(page + "?drawn=1", headers=framed)
    assert "$212,000" in again.text and "$168,000" not in again.text
    # Its newest version's card lists the same shares.
    listed = rpc.call("share.list", {"file_id": edited["file"]["id"]})["shares"]
    assert [s["id"] for s in listed] == [share["share"]["id"]]

    rpc.call("share.revoke", {"id": share["share"]["id"]})

    assert browser.get(page, headers={"x-atlas-viewer": "dana@acme.com"}).status_code == 404


@pytest.mark.usefixtures("served")
@pytest.mark.skipif(shutil.which("node") is None, reason="Canvases compile with Node")
def test_atlas_sharing_a_canvas_s_older_file_shares_the_canvas_listed_on_its_newest_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    canvas = run_tool(fake_openai, rpc, "WriteCanvas", {"contents": PIPELINE}).result
    edited = run_tool(
        fake_openai,
        rpc,
        "EditCanvas",
        {"canvas_id": canvas["canvas_id"], "old_string": '"$168,000"', "new_string": '"$212,000"'},
    ).result
    first = canvas["file"]

    run_tool(
        fake_openai,
        rpc,
        "ShareFile",
        {"file_id": first["id"], "file_name": first["name"], "people": ["dana@acme.com"]},
    )
    [card] = rpc.call("approval.list")["cards"]
    rpc.settle_review_turns()
    fake_openai.reply("Shared with Dana.")
    decide(rpc, card, "approve")
    updates_until_settled(rpc)

    [share] = rpc.call("share.list", {"file_id": edited["file"]["id"]})["shares"]
    assert share["people"] == ["dana@acme.com"]


@pytest.mark.skipif(shutil.which("node") is None, reason="Canvases compile with Node")
def test_canvas_list_says_who_can_open_each_canvas(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    canvas = run_tool(fake_openai, rpc, "WriteCanvas", {"contents": PIPELINE}).result
    file_id = canvas["file"]["id"]

    def sharing() -> list[str]:
        listed = run_tool(fake_openai, rpc, "ListCanvases", {}).result["canvases"]
        return [each["sharing"] for each in listed]

    assert sharing() == ["private"]
    rpc.call("share.create", {"file_id": file_id, "people": ["dana@acme.com"]})
    assert sharing() == ["named people"]
    link = rpc.call("share.create", {"file_id": file_id, "expires_in_days": 1})["share"]
    assert sharing() == ["a link"]
    rpc.call("share.revoke", {"id": link["id"]})
    assert sharing() == ["named people"]


def test_on_the_server_a_share_link_names_the_profile_the_gateway_routes_to(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    isolated_home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The server runs profile dana as Linux user atlas-dana, ATLAS_HOME <homes>/dana/.atlas and
    # `--profile dana` (infra/server/systemd/atlas-serve@.service); config.yaml names no profile.
    homes = tmp_path / "profiles"
    (homes / "dana").mkdir(parents=True)
    (homes / "dana" / ".atlas").symlink_to(isolated_home)
    monkeypatch.setattr(paths, "PROFILE_HOMES", homes)
    monkeypatch.setenv("ATLAS_HOME", str(homes / "dana" / ".atlas"))
    file_id = made(fake_openai, rpc)

    share = rpc.call("share.create", {"file_id": file_id, "expires_in_days": 7})["share"]

    assert path_of(share["url"]).startswith("/shared/dana.")
