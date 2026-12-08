"""Who gets what Atlas reads from a connected app, as Connect Google's notice names them: every
company a call can take some of it to under the settings and keys Atlas has now, each with what
it gets."""

import base64
from collections.abc import Iterator

import pytest

from atlas import config
from atlas.harness import own_model
from tests.api.keyless_engine import keyless_engine
from tests.api.rpc import Rpc
from tests.api.sales_quotes import price_list
from tests.fakes.fake_langfuse import ADDRESS, PUBLIC_KEY, SECRET_KEY
from tests.fakes.fake_model_providers import FakeProviders

CLAUDE_KEY = "sk-ant-api03-the-users-own-key"
EVERYTHING = "Everything Atlas reads, to do the work"
PICTURES = "Pictures, such as scanned PDF pages"
VIDEOS = "Videos from your mail and Drive"
DEEPGRAM = (
    "The sound of videos, replies it reads aloud, and names of people from your mail and"
    " calendar, to hear them as you speak"
)
TAVILY = "What it searches the web for, and pages it reads"
WEB_WATCHES = "What its routines watch the web for"


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


@pytest.fixture
def providers() -> Iterator[FakeProviders]:
    fake = FakeProviders(keys={CLAUDE_KEY})
    own_model.use_http(fake)
    yield fake
    own_model.use_http(None)


def _recipients(rpc: Rpc) -> list[tuple[str, str, bool]]:
    return [
        (each["shown"], each["gets"], each["runs_atlas"])
        for each in rpc.call("model_key.get", {})["recipients"]
    ]


# The suite runs Atlas's own model on OpenAI (`tests.suite_fixtures.SUITE_MODEL`).
ATLAS_S_COMPANY = "OpenAI"


def test_on_atlas_s_own_model_with_no_other_key_only_its_company_gets_it(rpc: Rpc) -> None:
    assert _recipients(rpc) == [(ATLAS_S_COMPANY, EVERYTHING, True)]


def test_on_a_claude_subscription_pictures_go_to_atlas_s_own_model(rpc: Rpc) -> None:
    config.save_line("model", "claude-subscription")

    assert _recipients(rpc) == [
        ("Anthropic", EVERYTHING, True),
        (ATLAS_S_COMPANY, PICTURES, False),
    ]


def test_on_a_chatgpt_subscription_pictures_and_videos_go_to_the_users_own_key(
    rpc: Rpc, providers: FakeProviders, monkeypatch: pytest.MonkeyPatch
) -> None:
    rpc.call(
        "model_key.save",
        {"provider": "anthropic", "model": "claude-sonnet-5-5", "key": CLAUDE_KEY},
    )
    config.save_line("model", "chatgpt-subscription")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")

    assert _recipients(rpc) == [
        ("OpenAI", EVERYTHING, True),
        (
            "Anthropic",
            "Pictures, such as scanned PDF pages; videos from your mail and Drive",
            False,
        ),
    ]


def test_each_service_with_a_key_on_this_engine_is_named_with_what_it_gets(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    config.save_line("model", "claude-subscription")
    for name in (
        "GEMINI_API_KEY",
        "TYPESAFE_API_KEY",
        "DEEPGRAM_API_KEY",
        "TAVILY_API_KEY",
        "PERPLEXITY_API_KEY",
        "OPENAI_API_KEY",
    ):
        monkeypatch.setenv(name, f"{name.lower()}-value")
    config.save_line("langfuse", f"{{address: {ADDRESS}}}")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)

    assert _recipients(rpc) == [
        ("Anthropic", EVERYTHING, True),
        (
            ATLAS_S_COMPANY,
            "Pictures, such as scanned PDF pages; descriptions of pictures you ask it to make,"
            " and any pictures you give it to work from",
            False,
        ),
        ("Gemini", VIDEOS, False),
        (
            "TypeSafe",
            "Each new email and calendar or Drive change, to decide whether it needs you",
            False,
        ),
        ("Deepgram", DEEPGRAM, False),
        ("Tavily", TAVILY, False),
        ("Perplexity", f"{WEB_WATCHES}; what it searches the web for", False),
        ("Langfuse at langfuse.test", "A copy of each AI call, to trace Atlas's work", False),
    ]


def test_a_company_that_gets_everything_has_one_line(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "openai-key")

    assert _recipients(rpc) == [(ATLAS_S_COMPANY, EVERYTHING, True)]


def test_with_no_ai_set_up_none_runs_atlas_but_the_services_are_still_named(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TYPESAFE_API_KEY", "typesafe")

    with keyless_engine(monkeypatch) as rpc:
        assert [shown for shown, _, _ in _recipients(rpc)] == ["TypeSafe"]


@pytest.mark.parametrize(
    ("keys", "named"),
    [
        (
            ("TYPESAFE_API_KEY",),
            [
                (
                    "TypeSafe",
                    "Each new email and calendar or Drive change, to decide whether it needs you",
                )
            ],
        ),
        (("DEEPGRAM_API_KEY",), [("Deepgram", DEEPGRAM)]),
        (("TAVILY_API_KEY",), [("Tavily", TAVILY)]),
        (("PERPLEXITY_API_KEY",), [("Perplexity", WEB_WATCHES)]),
        (
            ("TAVILY_API_KEY", "PERPLEXITY_API_KEY"),
            [("Tavily", TAVILY), ("Perplexity", f"{WEB_WATCHES}; what it searches the web for")],
        ),
        (("BLITZ_API_KEY",), [("Blitz", "The people and companies it looks up")]),
    ],
    ids=["typesafe", "deepgram", "tavily", "perplexity", "tavily-and-perplexity", "blitz"],
)
def test_a_service_is_named_whenever_a_call_can_take_some_of_it_there(
    rpc: Rpc,
    monkeypatch: pytest.MonkeyPatch,
    keys: tuple[str, ...],
    named: list[tuple[str, str]],
) -> None:
    price_list()
    for name in keys:
        monkeypatch.setenv(name, f"{name.lower()}-value")

    assert _recipients(rpc) == [
        (ATLAS_S_COMPANY, EVERYTHING, True),
        *((shown, gets, False) for shown, gets in named),
    ]


def test_blitz_is_not_named_until_this_profile_has_its_share(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    price_list(share=None)
    monkeypatch.setenv("BLITZ_API_KEY", "blitz")

    assert _recipients(rpc) == [(ATLAS_S_COMPANY, EVERYTHING, True)]


def test_the_chosen_image_provider_is_named_as_a_data_recipient(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    config.save_line("image_model", "xai-grok-imagine-image-2.0")
    monkeypatch.setenv("XAI_API_KEY", "xai-key")

    assert _recipients(rpc) == [
        (ATLAS_S_COMPANY, EVERYTHING, True),
        (
            "xAI",
            "Descriptions of pictures you ask it to make, and any pictures you give it to work"
            " from",
            False,
        ),
    ]
