"""A look at who holds Atlas's browser counts only when no Take over or Hand back of that chat was
under way as it began, or began since."""

import asyncio

from atlas.integrations.cloud_computer_screen import Presses


def test_a_look_begun_while_a_press_was_under_way_never_counts() -> None:
    async def looked() -> bool:
        presses = Presses()
        async with presses.pressing("chat"):
            stamp = presses.stamp("chat")
        return presses.none_since(stamp, "chat")

    assert not asyncio.run(looked())


def test_a_look_with_no_press_of_that_chat_under_way_counts() -> None:
    async def looked() -> bool:
        presses = Presses()
        async with presses.pressing("another chat"):
            stamp = presses.stamp("chat")
        return presses.none_since(stamp, "chat")

    assert asyncio.run(looked())


def test_a_quiet_look_counts() -> None:
    presses = Presses()
    stamp = presses.stamp("chat")

    assert presses.none_since(stamp, "chat")
