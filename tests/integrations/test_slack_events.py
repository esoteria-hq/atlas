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
    current = Binding("1" * 32, "T1", ("C0DEAL",), 2, "s" * 32, "U1")
    save(ROUTE, current)
    kept = keep_channel(key, stale, "D0NEW")
    assert kept == load(key)
    assert kept.channel_ids == ("C0DEAL", "D0NEW") and kept.revision == 2
    assert keep_channel(key, kept, "not-a-channel") == kept
