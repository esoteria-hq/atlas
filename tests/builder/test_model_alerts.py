"""Esoteria hears in the Accounts Slack channel when Atlas's model can't be called: one message as
a cause starts holding work, however many profiles and runs it holds, naming the cause in the
server's words, and one once no running profile's work waits on it any more."""

import json
import logging

import httpx
import pytest

from atlas.builder.builder import ModelProblem
from atlas.builder.telling import ServerTell
from tests.builder.test_builder import World
from tests.builder.test_builder import world as world

NO_KEY = "DeepSeek's key DEEPSEEK_API_KEY is missing on the server"
NO_CREDIT = "DeepSeek's account (key DEEPSEEK_API_KEY) is out of credit"
HOOK = "https://hooks.slack.com/services/T0/B0/accounts"


def model_said(world: World) -> list[str]:
    return [said for said in world.tell.slack_said if "model" in said]


def built(world: World, *emails: str) -> list[str]:
    for email in emails:
        world.free(email)
    world.run()
    profiles = [world.profile_of(a.id) for a in world.accounts.every_account()]
    return [profile for profile in profiles if profile is not None]


def test_slack_hears_once_when_the_model_cant_be_called_however_many_profiles_it_holds(
    world: World,
) -> None:
    priya, sam = built(world, "priya@acme.com", "sam@acme.com")
    world.hands.model_problems[priya] = ModelProblem(NO_KEY, held=3)
    world.hands.model_problems[sam] = ModelProblem(NO_KEY, held=1)

    world.run()
    world.later(60)
    world.hands.model_problems[sam] = ModelProblem(NO_KEY, held=40)
    world.later(60)

    assert model_said(world) == [
        f"Atlas's model can't be called: {NO_KEY}. Work waits for it in 2 profiles (4 runs)."
    ]


def test_slack_hears_once_more_when_no_profiles_work_waits_on_it_any_more(world: World) -> None:
    [priya] = built(world, "priya@acme.com")
    world.hands.model_problems[priya] = ModelProblem(NO_CREDIT, held=2)
    world.run()

    del world.hands.model_problems[priya]
    world.later(60)
    world.later(60)
    world.later(60)

    assert model_said(world) == [
        f"Atlas's model can't be called: {NO_CREDIT}. Work waits for it in 1 profile (2 runs).",
        f"Atlas's model can be called again, or no work waits for it any more: {NO_CREDIT}"
        " (it began 2 min ago).",
    ]


def test_a_held_run_trying_again_for_a_moment_isnt_the_problem_ending(world: World) -> None:
    """A held run's try lets the profile's problem go until it fails again (`try_again`): one
    sweep may land in between, so only a second sweep without it is the end."""
    [priya] = built(world, "priya@acme.com")
    world.hands.model_problems[priya] = ModelProblem(NO_KEY, held=1)
    world.run()

    for _ in range(5):
        del world.hands.model_problems[priya]
        world.later(60)
        world.hands.model_problems[priya] = ModelProblem(NO_KEY, held=1)
        world.later(60)

    assert len(model_said(world)) == 1


def test_a_new_cause_is_its_own_problem(world: World) -> None:
    [priya] = built(world, "priya@acme.com")
    world.hands.model_problems[priya] = ModelProblem(NO_KEY, held=1)
    world.run()

    world.hands.model_problems[priya] = ModelProblem(NO_CREDIT, held=1)
    world.later(60)
    world.later(60)

    said = model_said(world)
    assert len(said) == 3
    assert said[1].startswith(f"Atlas's model can't be called: {NO_CREDIT}.")
    assert said[2].startswith("Atlas's model can be called again") and NO_KEY in said[2]


def test_a_locked_profiles_held_work_isnt_the_servers_problem(world: World) -> None:
    account = world.free("priya@acme.com", until=world.clock[0] + 3600)
    world.run()
    priya = world.profile_of(account)
    assert priya is not None
    world.later(7200)
    world.hands.model_problems[priya] = ModelProblem(NO_KEY, held=5)

    world.later(60)

    assert model_said(world) == []


def test_a_profile_that_cant_be_read_never_ends_the_problem(world: World) -> None:
    priya, sam = built(world, "priya@acme.com", "sam@acme.com")
    world.hands.model_problems[priya] = ModelProblem(NO_KEY, held=1)
    world.run()

    del world.hands.model_problems[priya]
    world.hands.unreadable.add(sam)
    for _ in range(3):
        world.later(60)

    assert len(model_said(world)) == 1


def test_the_problem_reaches_the_webhook_escaped_and_without_one_only_the_log(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    posted: list[str] = []

    def slack(request: httpx.Request) -> httpx.Response:
        posted.append(json.loads(request.content)["text"])
        return httpx.Response(200, text="ok")

    [priya] = built(world, "priya@acme.com")
    world.hands.model_problems[priya] = ModelProblem("Kimi's key <KIMI_API_KEY> & more", held=1)
    world.builder.tell = ServerTell(None, HOOK, transport=httpx.MockTransport(slack))
    world.run()

    assert posted == [
        "Atlas's model can't be called: Kimi's key &lt;KIMI_API_KEY&gt; &amp; more."
        " Work waits for it in 1 profile (1 run)."
    ]

    del world.hands.model_problems[priya]
    world.builder.tell = ServerTell(None, None)
    with caplog.at_level(logging.INFO, logger="atlas.builder"):
        world.later(60)
        world.later(60)

    assert any("can be called again" in record.getMessage() for record in caplog.records)
