"""Sharing a file Atlas made."""

import shutil
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from tests.api.conftest import CADDY
from tests.api.page_styles import nonce_alone, styled_only_by_its_own_style
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.test_ws_canvases import PIPELINE
from tests.api.tool_runs import run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI

NOTES: dict[str, Any] = {"name": "Acme notes.docx", "blocks": [{"text": "Acme renews at 48,000."}]}


pytestmark = pytest.mark.usefixtures("served")


@pytest.fixture
def rpc(hosted_rpc: Rpc) -> Rpc:
    return hosted_rpc


def made(fake_openai: FakeOpenAI, rpc: Rpc) -> str:
    return run_tool(fake_openai, rpc, "WriteDocument", NOTES).result["file"]["id"]


def path_of(url: str) -> str:
    return url[url.index("/shared/") :]


def test_a_new_file_has_no_shares(fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient) -> None:
    file_id = made(fake_openai, rpc)

    assert rpc.call("share.list", {"file_id": file_id}) == {"shares": [], "reachable": True}
    assert browser.get("/shared/x.y").status_code == 404


def test_an_atlas_nobody_else_can_reach_hands_out_no_link(
    fake_openai: FakeOpenAI, rpc: Rpc, client: TestClient
) -> None:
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
    assert [(line["label"], line["value"]) for line in card["body"]["tool_action"]["lines"]] == [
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
    direct = browser.get(page + "?drawn=1", headers={"x-atlas-viewer": "dana@acme.com"})
    on_top = browser.get(
        page + "?drawn=1",
        headers={"x-atlas-viewer": "dana@acme.com", "sec-fetch-dest": "document"},
    )

    assert opened.status_code == 200 and "// the kit" not in opened.text
    assert f'<iframe src="{page}?drawn=1&theme=light"' in opened.text
    outer = opened.headers["content-security-policy"]
    assert "default-src 'none'" in outer and "frame-src 'self'" in outer
    assert styled_only_by_its_own_style(opened.text, outer), outer
    assert drawn.status_code == 200
    assert "// the kit" in drawn.text and "$168,000" in drawn.text
    policy = drawn.headers["content-security-policy"]
    assert "sandbox allow-scripts" in policy and "default-src 'none'" in policy
    assert "connect-src" not in policy and "allow-same-origin" not in policy
    assert "frame-ancestors 'self'" in policy
    assert nonce_alone(drawn.text, policy) is not None, policy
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
    listed = rpc.call("share.list", {"file_id": edited["file"]["id"]})["shares"]
    assert [s["id"] for s in listed] == [share["share"]["id"]]

    rpc.call("share.revoke", {"id": share["share"]["id"]})

    assert browser.get(page, headers={"x-atlas-viewer": "dana@acme.com"}).status_code == 404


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
    homes = tmp_path / "profiles"
    (homes / "dana").mkdir(parents=True)
    (homes / "dana" / ".atlas").symlink_to(isolated_home)
    monkeypatch.setattr(paths, "PROFILE_HOMES", homes)
    monkeypatch.setenv("ATLAS_HOME", str(homes / "dana" / ".atlas"))
    file_id = made(fake_openai, rpc)

    share = rpc.call("share.create", {"file_id": file_id, "expires_in_days": 7})["share"]

    assert path_of(share["url"]).startswith("/shared/dana.")


@pytest.mark.skipif(shutil.which("node") is None, reason="Canvases compile with Node")
def test_a_shared_canvas_supports_theme_toggle_print_pdf_and_never_reads_live_sources(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas.tools import registry
    from atlas.tools.registry import Account, JsonObject, ToolContext
    from tests.api.test_ws_canvas_live import live_module

    calls: list[JsonObject] = []

    def deals(args: JsonObject, _context: ToolContext) -> str:
        calls.append(args)
        return '{"open": 41}'

    registry.register(
        "ReadSharedCrmDeals",
        {"description": "Open deals.", "parameters": {"type": "object"}},
        deals,
        needs=Account("crm"),
        namespace="apps",
        step=("check", "open deals"),
        row=("Read deals", "reads"),
    )
    try:
        runtime = tmp_path / "runtime.js"
        runtime.write_text("window.AtlasCanvas = { mount() {} }; // kit")
        monkeypatch.setattr(paths, "canvas_runtime", lambda: runtime)
        source = live_module(
            {
                "deals": {
                    "kind": "connector",
                    "tool": "ReadSharedCrmDeals",
                    "arguments": {"stage": "Negotiation"},
                    "snapshot": {"open": 0},
                }
            }
        )
        canvas = run_tool(fake_openai, rpc, "WriteCanvas", {"contents": source}).result
        rpc.call("canvas.allow_live", {"file_id": canvas["file"]["id"]})
        assert len(calls) == 1

        share = rpc.call("share.create", {"file_id": canvas["file"]["id"], "expires_in_days": 7})[
            "share"
        ]
        page = path_of(share["url"])

        light = browser.get(page)
        assert light.status_code == 200
        assert "Live pipeline" in light.text
        assert "Saved snapshot · private connectors are never queried" in light.text
        assert 'href="?theme=dark"' in light.text
        assert 'href="?print=1" target="_blank" rel="noopener"' in light.text
        assert f'<iframe src="{page}?drawn=1&theme=light"' in light.text
        assert "<script" not in light.text
        assert styled_only_by_its_own_style(light.text, light.headers["content-security-policy"])

        dark = browser.get(page + "?theme=dark")
        assert dark.status_code == 200
        assert 'data-theme="dark"' in dark.text
        assert 'href="?theme=light"' in dark.text
        assert f'<iframe src="{page}?drawn=1&theme=dark"' in dark.text
        assert styled_only_by_its_own_style(dark.text, dark.headers["content-security-policy"])

        drawn_dark = browser.get(page + "?drawn=1&theme=dark", headers={"sec-fetch-dest": "iframe"})
        assert drawn_dark.status_code == 200
        assert 'data-theme="dark"' in drawn_dark.text
        assert '"shared":true' in drawn_dark.text
        assert '"open":41' in drawn_dark.text or '"open": 41' in drawn_dark.text
        assert (
            nonce_alone(drawn_dark.text, drawn_dark.headers["content-security-policy"]) is not None
        )

        printable = browser.get(page + "?print=1")
        assert printable.status_code == 200
        assert "<iframe" not in printable.text
        assert 'data-theme="light"' in printable.text
        assert '"shared":true' in printable.text
        assert '"open":41' in printable.text or '"open": 41' in printable.text
        assert "@media print" in printable.text
        print_policy = printable.headers["content-security-policy"]
        assert "sandbox allow-scripts" in print_policy and "default-src 'none'" in print_policy
        assert nonce_alone(printable.text, print_policy) is not None

        assert len(calls) == 1
    finally:
        registry.unregister("ReadSharedCrmDeals")
