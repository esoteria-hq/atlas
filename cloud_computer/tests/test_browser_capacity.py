"""How many task browsers a machine keeps at once follows its memory (`--browser-limit auto`):
about 1.5 GiB each once 1 GiB is kept for everything else, never fewer than two or more than
eight. Measured 2026-10-17 on the 4 GB machine: four browsers ran it out of memory, two left
about 2.5 GB free (docs/adr/2026-10-21-browser-capacity-follows-the-machines-memory.md)."""

from cloud_computer.cli import browser_limit

GIB = 1024**3


def test_the_initial_4_gb_machine_keeps_two() -> None:
    assert browser_limit("auto", memory=int(3.75 * GIB)) == 2


def test_larger_machines_keep_more_up_to_eight() -> None:
    assert browser_limit("auto", memory=int(7.6 * GIB)) == 4
    assert browser_limit("auto", memory=int(15.4 * GIB)) == 8
    assert browser_limit("auto", memory=64 * GIB) == 8


def test_a_tiny_machine_still_keeps_two() -> None:
    assert browser_limit("auto", memory=2 * GIB) == 2


def test_a_number_given_is_kept() -> None:
    assert browser_limit("3", memory=64 * GIB) == 3
