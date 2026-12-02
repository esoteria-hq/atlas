"""A deleted folder never traps a retained Graph cursor ahead of surviving folders."""

import asyncio
import json
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api import graph_mail_folders
from atlas.connections.reach import Using, reach_by_id
from atlas.integrations.errors import ProviderError
from atlas.integrations.providers import Providers
from atlas.store import db
from tests.api.google_accounts import connect_microsoft
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_microsoft import FakeMicrosoft


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": False}


@pytest.mark.parametrize("window", [False, True])
def test_a_deleted_cursor_folder_preserves_progress_and_continues_remaining_folders(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    clock: MovableClock,
    window: bool,
) -> None:
    account = connect_microsoft(rpc, browser, fake_microsoft, "rep@contoso.com")
    fake_microsoft.answer(
        "GET",
        "/me/mailFolders/gone/messages" + ("" if window else "/delta"),
        {"error": {"code": "ErrorItemNotFound", "message": "Folder deleted"}},
        status=404,
    )
    base = "https://graph.microsoft.com/v1.0/me/mailFolders/"
    links = {"gone": base + "gone/messages/delta", "inbox": base + "inbox/messages/delta"}
    cursor = json.dumps(
        {
            "remaining": ["gone", "inbox"],
            "next": None,
            "links": links,
            "done": {"already-read": "committed-delta"},
        }
    )
    fake_microsoft.answer(
        "GET",
        "/me/mailFolders/inbox/messages" + ("" if window else "/delta"),
        {
            "value": [{"id": "surviving-mail", "isDraft": False}],
            "@odata.deltaLink": "surviving-delta",
        },
    )
    with closing(db.connect()) as database:
        reach = reach_by_id(Using(database, Providers(fake_microsoft.provider()), clock), account)
        assert reach is not None
        if window:
            first = asyncio.run(
                graph_mail_folders.page(reach, after=1, before=clock().timestamp(), cursor=cursor)
            )
            assert first.messages == [] and first.cursor
            second = asyncio.run(
                graph_mail_folders.page(
                    reach, after=1, before=clock().timestamp(), cursor=first.cursor
                )
            )
        else:
            first = asyncio.run(
                graph_mail_folders.changes(reach, json.dumps(links), cursor=cursor, since=1)
            )
            assert first is not None and first.messages == [] and first.cursor
            second = asyncio.run(
                graph_mail_folders.changes(reach, json.dumps(links), cursor=first.cursor, since=1)
            )
            assert second is not None
            assert json.loads(second.marker or "{}") == {
                "already-read": "committed-delta",
                "inbox": "surviving-delta",
            }
    assert second is not None
    assert [message.provider_id for message in second.messages] == ["surviving-mail"]
    assert second.cursor is None


def test_a_cursor_folder_permission_error_is_not_treated_as_deletion(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    clock: MovableClock,
) -> None:
    account = connect_microsoft(rpc, browser, fake_microsoft, "rep@contoso.com")
    fake_microsoft.answer(
        "GET",
        "/me/mailFolders/private/messages",
        {"error": {"code": "ErrorAccessDenied", "message": "Permission denied"}},
        status=403,
    )
    with closing(db.connect()) as database:
        reach = reach_by_id(Using(database, Providers(fake_microsoft.provider()), clock), account)
        assert reach is not None
        with pytest.raises(ProviderError):
            asyncio.run(
                graph_mail_folders.page(
                    reach,
                    after=1,
                    before=clock().timestamp(),
                    cursor=json.dumps({"remaining": ["private"], "next": None}),
                )
            )
