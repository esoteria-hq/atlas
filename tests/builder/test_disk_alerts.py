"""Esoteria hears in the Accounts Slack channel when the server's disk is over 85% used: once as it
crosses, again each day it stays over, and once when it's back under."""

from atlas.builder.builder import Disk
from atlas.gateway.plans import DAY
from atlas.units import GIB as GB
from tests.builder.test_builder import World
from tests.builder.test_builder import world as world

HOUR = 3600


def disk_said(world: World) -> list[str]:
    return [said for said in world.tell.slack_said if "disk" in said]


def test_a_disk_under_85_percent_says_nothing(world: World) -> None:
    world.hands.disk = Disk(used=24 * GB, free=5 * GB)

    world.run()

    assert disk_said(world) == []


def test_slack_hears_as_the_disk_goes_over_85_percent_and_again_each_day_it_stays(
    world: World,
) -> None:
    world.hands.disk = Disk(used=28 * GB, free=1 * GB)

    world.run()
    for _ in range(23):
        world.later(HOUR)
    assert disk_said(world) == [
        "The server's disk is 97% full (1.0 GB free): past 85% the daily backups and a deploy's"
        " database copies are refused."
    ]

    world.later(HOUR)
    world.later(HOUR)
    assert disk_said(world)[1:] == [
        "The server's disk is still 97% full (1.0 GB free), over 85% for 24 h 0 min."
    ]


def test_slack_hears_once_when_the_disk_is_back_under(world: World) -> None:
    world.hands.disk = Disk(used=26 * GB, free=3 * GB)
    world.run()

    world.hands.disk = Disk(used=20 * GB, free=9 * GB)
    world.later(2 * HOUR)
    world.later(60)
    world.later(DAY)

    assert disk_said(world)[1:] == [
        "The server's disk is back under 85% full: 69% (9.0 GB free); it was over for 2 h 0 min."
    ]


def test_a_disk_that_cant_be_read_changes_nothing(world: World) -> None:
    world.hands.disk = Disk(used=28 * GB, free=1 * GB)
    world.run()

    world.hands.disk = None
    world.later(60)
    world.later(60)

    assert len(disk_said(world)) == 1
