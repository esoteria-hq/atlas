"""Why a connector is worth connecting, on its tile: an app the user has not connected whose
signed-in site they had in front on their Mac (Glances) on enough different days lately carries
that, counted by code, beside its fixed line (connector.list's `why`)."""

import datetime
from contextlib import closing
from typing import Any

from atlas.store import glances
from atlas.store.connections import save_connection
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock

DAY = 86_400.0


def had_open(clock: MovableClock, url: str, *days_ago: int, per_day: int = 1) -> None:
    """Glances of `url` in front on the Mac, `per_day` of them on each of `days_ago`."""
    now = clock.now.timestamp()
    with closing(connect()) as database:
        glances.keep(
            database,
            [
                glances.NewGlance(
                    id=f"{url}-{ago}-{n}",
                    device_id="mac-1",
                    taken_at=(taken := now - ago * DAY - n * 60),
                    day=datetime.datetime.fromtimestamp(taken, datetime.UTC).date().isoformat(),
                    app="Safari",
                    bundle_id="com.apple.Safari",
                    title="Dashboard",
                    url=url,
                    text="Balances",
                )
                for ago in days_ago
                for n in range(per_day)
            ],
            now=now,
        )


def why(rpc: Rpc, connector_id: str) -> Any:
    listed = rpc.call("connector.list")["connectors"]
    return next(c for c in listed if c["id"] == connector_id)["why"]


def test_an_app_open_on_too_few_days_has_no_why(rpc: Rpc, clock: MovableClock) -> None:
    had_open(clock, "https://app.mercury.com/dashboard", 1, 4, per_day=5)

    assert why(rpc, "mercury") is None


def test_an_app_open_on_enough_days_says_on_how_many(rpc: Rpc, clock: MovableClock) -> None:
    had_open(clock, "https://app.mercury.com/dashboard", 1, 4, 9, per_day=2)
    had_open(clock, "https://app.mercury.com/transactions?page=2", 9, 12, 20)
    # Older than the month counted.
    had_open(clock, "https://app.mercury.com/dashboard", 40, 50)

    assert why(rpc, "mercury") == "Open on 5 days in the past month."
    assert why(rpc, "linear") is None


def test_a_connected_app_has_no_why(rpc: Rpc, clock: MovableClock) -> None:
    had_open(clock, "https://app.mercury.com/dashboard", 1, 2, 3, 4)
    with closing(connect()) as database:
        save_connection(
            database, provider="mercury", address="maya@northwind.io", name="Maya", scopes=(), now=0
        )
        database.commit()

    assert why(rpc, "mercury") is None


def test_a_page_of_no_apps_site_is_no_ones_why(rpc: Rpc, clock: MovableClock) -> None:
    had_open(clock, "https://mercury.example.com/dashboard", 1, 2, 3, 4)
    had_open(clock, "https://news.ycombinator.com/item?id=1", 1, 2, 3, 4)

    assert all(c["why"] is None for c in rpc.call("connector.list")["connectors"])


def test_an_apps_signed_in_site_counts_by_its_subdomains_too(rpc: Rpc, clock: MovableClock) -> None:
    had_open(clock, "https://acme.atlassian.net/jira/board", 1, 2)
    had_open(clock, "https://wiki.atlassian.net/home", 3)

    assert why(rpc, "atlassian") == "Open on 3 days in the past month."


def test_every_day_counts_however_many_other_sites_the_user_had_open(
    rpc: Rpc, clock: MovableClock
) -> None:
    every_day = [ago for ago in range(31) if ago != 5]
    had_open(clock, "https://linear.app/acme/issues", *every_day)
    for site in range(300):
        had_open(clock, f"https://site{site}.example.com/page", *range(31))

    assert why(rpc, "linear") == "Open on 30 days in the past month."


def test_the_whys_are_counted_once_an_hour_at_most_and_again_on_a_new_day(
    rpc: Rpc, clock: MovableClock
) -> None:
    had_open(clock, "https://linear.app/acme/issues", 1, 2)
    assert why(rpc, "linear") is None

    had_open(clock, "https://linear.app/acme/issues", 3, 4)
    clock.now += datetime.timedelta(minutes=50)
    assert why(rpc, "linear") is None, "counted again within the hour"

    clock.now += datetime.timedelta(minutes=15)
    assert why(rpc, "linear") == "Open on 4 days in the past month."

    midnight = datetime.datetime.combine(
        clock.now.date() + datetime.timedelta(days=1), datetime.time(), datetime.UTC
    )
    clock.now = midnight - datetime.timedelta(minutes=30)
    assert why(rpc, "linear") == "Open on 4 days in the past month."
    had_open(clock, "https://linear.app/acme/issues", 7)
    clock.now = midnight + datetime.timedelta(minutes=5)
    assert why(rpc, "linear") == "Open on 5 days in the past month.", "a new day counts again"


def test_a_why_is_gone_at_once_after_forget_everything(rpc: Rpc, clock: MovableClock) -> None:
    had_open(clock, "https://linear.app/acme/issues", 1, 2, 3, 4)
    assert why(rpc, "linear") == "Open on 4 days in the past month."

    rpc.call("rep.forget")  # allow-word: rep - the method's name
    clock.now += datetime.timedelta(minutes=10)

    assert why(rpc, "linear") is None


def test_a_why_is_gone_at_once_after_a_forget_takes_its_glances(
    rpc: Rpc, clock: MovableClock
) -> None:
    had_open(clock, "https://linear.app/acme/issues", 1, 2, 3, 4)
    had_open(clock, "https://news.ycombinator.com/item?id=1", 1, 2)
    assert why(rpc, "linear") == "Open on 4 days in the past month."

    rpc.call("memory.forget", {"text": "linear"})
    clock.now += datetime.timedelta(minutes=10)

    assert why(rpc, "linear") is None


def test_glances_kept_after_a_count_of_none_are_counted_at_once(
    rpc: Rpc, clock: MovableClock
) -> None:
    assert why(rpc, "linear") is None

    had_open(clock, "https://linear.app/acme/issues", 1, 2, 3)

    assert why(rpc, "linear") == "Open on 3 days in the past month."
