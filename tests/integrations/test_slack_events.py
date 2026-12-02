"""One app-wide Slack route keeps a protected binding for each of the Profile's workspaces."""

from atlas.integrations.slack_events import Binding, at_route, for_connection, load, save

ROUTE = "c" * 32


def test_a_second_workspace_on_the_app_wide_route_keeps_the_first() -> None:
    first = Binding("1" * 32, "T1", ("C0DEAL",), 1, "s" * 32)
    second = Binding("2" * 32, "T2", ("C0OTHER",), 1, "s" * 32)
    keys = [save(ROUTE, first), save(ROUTE, second)]
    assert [load(key) for key in keys] == [first, second]
    assert for_connection("1" * 32) == [(keys[0], first)]
    assert sorted(at_route(ROUTE)) == sorted(zip(keys, (first, second), strict=True))
    assert load(ROUTE) is None and load(ROUTE + "-" + "3" * 32) is None


def test_keeping_a_channel_widens_the_saved_binding_never_an_older_copy() -> None:
    from atlas.integrations.slack_events import keep_channel

    stale = Binding("1" * 32, "T1", ("C0DEAL", "C0LEFT"), 1, "s" * 32, "U1")
    key = save(ROUTE, stale)
    # A list refresh saved a newer binding while the event was being read.
    current = Binding("1" * 32, "T1", ("C0DEAL",), 2, "s" * 32, "U1")
    save(ROUTE, current)
    kept = keep_channel(key, stale, "D0NEW")
    assert kept == load(key)
    assert kept.channel_ids == ("C0DEAL", "D0NEW") and kept.revision == 2
    assert keep_channel(key, kept, "not-a-channel") == kept


def test_a_binding_saved_before_member_ids_were_kept_still_loads() -> None:
    import json

    from atlas import paths

    legacy = {"connection_id": "1" * 32, "workspace_id": "T1", "channel_ids": ["C0DEAL"],
              "revision": 3, "secret": "s" * 32}  # fmt: skip
    paths.credentials_dir().mkdir(parents=True, exist_ok=True)
    key = ROUTE + "-" + "1" * 32
    (paths.credentials_dir() / f"slack-event-{key}.json").write_text(json.dumps(legacy))
    assert load(key) == Binding("1" * 32, "T1", ("C0DEAL",), 3, "s" * 32, "")
