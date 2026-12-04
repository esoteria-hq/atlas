"""A self-hosted Atlas's chat is told it runs on the user's own computer; a hosted chat's prompt
keeps its bytes."""

from atlas import paths
from atlas.harness.computer_sections import SELF_HOSTED
from tests.harness.test_chat_v2_prompt import chat


def _who_you_are(text: str) -> str:
    return text.split("\n## Who you are\n", 1)[1].split("\n\n", 1)[0]


def test_a_self_hosted_chat_is_told_who_runs_it_and_that_esoteria_sees_nothing_it_keeps() -> None:
    who = _who_you_are(chat())

    assert (
        "This Atlas is self-hosted: the user runs it on their own computer rather than on"
        " Esoteria's server, and Esoteria can't see anything it keeps."
    ) in who
    assert who.index("Other people are not your principal") < who.index("self-hosted")


def test_a_hosted_chat_hears_nothing_of_self_hosting_and_is_otherwise_the_same() -> None:
    self_hosted = chat()
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text("profile: dana\n")

    hosted = chat()

    assert "self-hosted" not in hosted
    assert self_hosted.replace(f"\n{SELF_HOSTED}", "") == hosted
