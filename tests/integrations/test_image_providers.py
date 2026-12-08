"""Each image provider is asked for a picture as its docs say, its answer read for the picture and
its cost, a refused key named as the provider's, and a pasted key checked with the cheapest read
it documents. The answers are shaped as each provider's docs show them, read 2026-12-07
(docs/adr/2026-12-07-the-user-picks-who-makes-atlass-pictures.md)."""

import asyncio
import base64
import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx2
import pytest

from atlas import image_models
from atlas.image_models import ImageModel
from atlas.integrations import image_providers
from atlas.integrations.image_providers import KeyCheck, Made, NotMade, Reference
from tests.fakes.fake_image_providers import GOOD_KEY, FakeImageProviders, picture

type Json = dict[str, Any]
type Answer = Callable[[httpx2.Request], httpx2.Response]

KEY = "sk-test-0123456789"
PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRmade"
JPEG = b"\xff\xd8\xff\xe0made"
B64 = base64.b64encode(PNG).decode()
DESK = Reference("desk.jpg", "image/jpeg", b"\xff\xd8\xff\xe0desk")


@dataclass
class Apis:
    """The providers' APIs, each request kept and answered by the first route its URL starts
    with."""

    routes: list[tuple[str, Answer]] = field(default_factory=list[tuple[str, Answer]])
    sent: list[httpx2.Request] = field(default_factory=list[httpx2.Request])

    def on(self, url: str, answer: Answer) -> None:
        self.routes.append((url, answer))

    def answer(self, request: httpx2.Request) -> httpx2.Response:
        request.read()
        self.sent.append(request)
        for url, answer in self.routes:
            if str(request.url).startswith(url):
                return answer(request)
        return httpx2.Response(404, json={"error": {"message": f"no route {request.url}"}})

    def client(self, timeout: float = 0) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.MockTransport(self.answer))


@pytest.fixture
def apis(monkeypatch: pytest.MonkeyPatch) -> Iterator[Apis]:
    fake = Apis()
    monkeypatch.setattr(image_providers, "http_client", fake.client)
    monkeypatch.setattr(image_providers, "POLL_SECONDS", 0)
    yield fake


def _body(request: httpx2.Request) -> Json:
    return json.loads(request.content)


def _json(body: Json, status: int = 200) -> Answer:
    return lambda _request: httpx2.Response(status, json=body)


@dataclass(frozen=True)
class Case:
    """A provider's documented answer to one picture, where it is asked, how the key and ratio go,
    and what Atlas makes of the answer."""

    model: ImageModel
    url: str
    key_header: tuple[str, str]
    answer: Callable[[Apis], None]
    ratio_sent: Callable[[httpx2.Request], object]
    references_sent: Callable[[httpx2.Request], object]
    made: Made


def _openai(apis: Apis) -> None:
    usage = {
        "input_tokens": 40,
        "input_tokens_details": {"text_tokens": 40, "image_tokens": 0},
        "output_tokens": 4_000,
    }
    for kind in ("generations", "edits"):
        apis.on(
            f"https://api.openai.com/v1/images/{kind}",
            _json({"data": [{"b64_json": B64}], "usage": usage}),
        )


def _multipart_pictures(request: httpx2.Request) -> int:
    return request.content.count(b'name="image[]"')


def _gemini(apis: Apis) -> None:
    picture = {"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(JPEG).decode()}}
    apis.on(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-nano-banana-2.1:",
        _json({"candidates": [{"content": {"parts": [{"text": "Here."}, picture]}}]}),
    )


def _xai(apis: Apis) -> None:
    answer = {
        "data": [{"b64_json": base64.b64encode(JPEG).decode(), "mime_type": "image/jpeg"}],
        "usage": {"cost_in_usd_ticks": 400_000_000},
    }
    apis.on("https://api.x.ai/v1/images/", _json(answer))


def _xai_pictures(request: httpx2.Request) -> int:
    body = _body(request)
    return len(body.get("images", [])) + ("image" in body)


def _bfl(apis: Apis) -> None:
    polls = iter([{"status": "Pending"}, {"status": "Ready", "result": {"sample": SAMPLE}}])
    apis.on(
        "https://api.bfl.ai/v1/flux-3.1-image",
        _json({"id": "job-1", "polling_url": POLLING, "cost": 1.5}),
    )
    apis.on(POLLING, lambda _request: httpx2.Response(200, json=next(polls)))
    apis.on(SAMPLE, lambda _request: httpx2.Response(200, content=PNG, headers=PNG_TYPE))


POLLING = "https://api.us.bfl.ai/v1/get_result?id=job-1"
SAMPLE = "https://delivery.bfl.ai/results/job-1/sample.png?sig=abc"
PNG_TYPE = {"content-type": "image/png"}


def _openrouter(apis: Apis) -> None:
    answer = {
        "data": [{"b64_json": B64, "media_type": "image/png"}],
        "usage": {"cost": 0.0352},
    }
    apis.on("https://openrouter.ai/api/v1/images", _json(answer))


CASES = [
    Case(
        image_models.GPT_IMAGE_2,
        "https://api.openai.com/v1/images/",
        ("authorization", f"Bearer {KEY}"),
        _openai,
        lambda request: _body(request)["size"],
        _multipart_pictures,
        # 40 text tokens at $5 and 4,000 picture tokens at $30 per million.
        Made(PNG, "image/png", 0.1202, 40, 4_000),
    ),
    Case(
        image_models.NANO_BANANA,
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-nano-banana-2.1:"
        "generateContent",
        ("x-goog-api-key", KEY),
        _gemini,
        lambda request: _body(request)["generationConfig"]["imageConfig"]["aspectRatio"],
        lambda request: len(_body(request)["contents"][0]["parts"]) - 1,
        Made(JPEG, "image/jpeg", 0.0336),
    ),
    Case(
        image_models.GROK_IMAGINE,
        "https://api.x.ai/v1/images/",
        ("authorization", f"Bearer {KEY}"),
        _xai,
        lambda request: _body(request)["aspect_ratio"],
        _xai_pictures,
        # 400 million ticks, at 10 billion to the dollar.
        Made(JPEG, "image/jpeg", 0.04),
    ),
    Case(
        image_models.FLUX_3_1,
        "https://api.bfl.ai/v1/flux-3.1-image",
        ("x-key", KEY),
        _bfl,
        lambda request: _body(request)["aspect_ratio"],
        lambda request: len(_body(request).get("images", [])),
        # 1.5 credits, at 100 to the dollar.
        Made(PNG, "image/png", 0.015),
    ),
    Case(
        image_models.OPENROUTER_NANO_BANANA,
        "https://openrouter.ai/api/v1/images",
        ("authorization", f"Bearer {KEY}"),
        _openrouter,
        lambda request: _body(request)["aspect_ratio"],
        lambda request: len(_body(request).get("input_references", [])),
        Made(PNG, "image/png", 0.0352),
    ),
]
BY_PROVIDER = pytest.mark.parametrize("case", CASES, ids=lambda case: case.model.provider.id)


def _make(model: ImageModel, ratio: image_models.Ratio = "1:1", *refs: Reference) -> Made:
    return asyncio.run(image_providers.make(model, KEY, "A red fox in snow.", ratio, refs))


def test_every_image_model_has_a_documented_case() -> None:
    assert {case.model for case in CASES} == set(image_models.CHOICES)


@BY_PROVIDER
def test_a_picture_is_asked_for_as_documented_and_its_answer_read(apis: Apis, case: Case) -> None:
    case.answer(apis)

    made = _make(case.model, "16:9")

    asked = apis.sent[0]
    assert str(asked.url).startswith(case.url)
    name, value = case.key_header
    assert asked.headers[name] == value
    assert case.ratio_sent(asked) == ("1536x864" if case.model.provider.id == "openai" else "16:9")
    assert case.references_sent(asked) == 0
    assert made == case.made


@BY_PROVIDER
def test_a_picture_is_made_from_the_reference_pictures_given(apis: Apis, case: Case) -> None:
    case.answer(apis)

    _make(case.model, "1:1", DESK, DESK)

    assert case.references_sent(apis.sent[0]) == 2


@BY_PROVIDER
def test_a_refused_key_says_which_provider_refused_it_and_costs_nothing(
    apis: Apis, case: Case
) -> None:
    apis.on("https://", _json({"error": {"message": "Incorrect API key provided"}}, 401))

    with pytest.raises(NotMade) as refused:
        _make(case.model)

    assert str(refused.value) == (
        f"{case.model.provider.name} refused the key, so no picture was made. "
        "Check it in Settings › Image."
    )
    assert refused.value.cost_usd == 0


def test_a_picture_the_provider_turns_down_gives_its_reason_and_costs_nothing(
    apis: Apis,
) -> None:
    refusal = {"error": {"message": "Your request was rejected by the safety system."}}
    apis.on("https://api.openai.com/", _json(refusal, 400))

    with pytest.raises(NotMade) as refused:
        _make(image_models.GPT_IMAGE_2)

    assert str(refused.value) == (
        "OpenAI didn't make the picture: Your request was rejected by the safety system."
    )
    assert refused.value.cost_usd == 0


def test_a_picture_gemini_wont_make_says_its_reason(apis: Apis) -> None:
    apis.on(
        "https://generativelanguage.googleapis.com/",
        _json({"candidates": [{"finishReason": "IMAGE_SAFETY"}]}),
    )

    with pytest.raises(NotMade) as refused:
        _make(image_models.NANO_BANANA)

    assert str(refused.value) == (
        "Google Gemini didn't make the picture: it gave the reason IMAGE_SAFETY."
    )


def test_a_picture_flux_moderated_names_the_reasons_and_may_have_been_billed(
    apis: Apis,
) -> None:
    apis.on(
        "https://api.bfl.ai/v1/flux-3.1-image",
        _json({"id": "job-1", "polling_url": POLLING, "cost": 3}),
    )
    moderated = {
        "status": "Content Moderated",
        "result": None,
        "details": {"Moderation Reasons": ["Violence"]},
    }
    apis.on(POLLING, _json(moderated))

    with pytest.raises(NotMade) as refused:
        _make(image_models.FLUX_3_1)

    assert str(refused.value) == "Black Forest Labs didn't make the picture: Violence."
    assert refused.value.cost_usd is None


def test_a_provider_that_doesnt_answer_makes_nothing_and_its_cost_stays_unknown(
    apis: Apis,
) -> None:
    def unreachable(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("out of reach", request=request)

    apis.on("https://", unreachable)

    with pytest.raises(NotMade) as failed:
        _make(image_models.GROK_IMAGINE)

    assert str(failed.value) == "xAI didn't answer, so no picture was made."
    assert failed.value.cost_usd is None


# Each provider's free read for a key, and its documented answer to a key it refuses.
CHECKS: list[tuple[image_models.ImageProvider, str, int, Json]] = [
    (image_models.OPENAI, "https://api.openai.com/v1/models", 401, {"error": {}}),
    (
        image_models.GEMINI,
        "https://generativelanguage.googleapis.com/v1beta/models",
        400,
        {"error": {"status": "INVALID_ARGUMENT", "details": [{"reason": "API_KEY_INVALID"}]}},
    ),
    (
        image_models.XAI,
        "https://api.x.ai/v1/api-key",
        400,
        {"code": "invalid-argument", "error": "Incorrect API key provided."},
    ),
    (image_models.BFL, "https://api.bfl.ai/v1/credits", 403, {"detail": "Not authenticated"}),
    (image_models.OPENROUTER, "https://openrouter.ai/api/v1/key", 401, {"error": {"code": 401}}),
]
BY_CHECK = pytest.mark.parametrize(
    ("provider", "url", "status", "refusal"), CHECKS, ids=[each[0].id for each in CHECKS]
)


@BY_CHECK
def test_a_key_that_works_is_said_to_work(
    apis: Apis, provider: image_models.ImageProvider, url: str, status: int, refusal: Json
) -> None:
    apis.on(url, _json({"data": []}))

    checked = asyncio.run(image_providers.check_key(provider, KEY))

    assert checked == KeyCheck(True, f"Your {provider.name} key works.")
    [asked] = apis.sent
    assert (asked.method, str(asked.url)) == ("GET", url)
    assert KEY in " ".join(asked.headers.values())


@BY_CHECK
def test_a_key_the_provider_refuses_is_said_to_be_refused(
    apis: Apis, provider: image_models.ImageProvider, url: str, status: int, refusal: Json
) -> None:
    apis.on(url, _json(refusal, status))

    checked = asyncio.run(image_providers.check_key(provider, KEY))

    assert checked == KeyCheck(
        False, f"{provider.name} refused this key. Check you copied all of it."
    )


def test_a_key_xai_has_turned_off_is_said_to_be_refused(apis: Apis) -> None:
    apis.on("https://api.x.ai/", _json({"api_key_blocked": False, "api_key_disabled": True}))

    checked = asyncio.run(image_providers.check_key(image_models.XAI, KEY))

    assert not checked.works


def test_a_key_not_shaped_as_bfls_are_is_said_to_be_refused(apis: Apis) -> None:
    apis.on("https://api.bfl.ai/", _json({"detail": "Invalid API key format"}, 422))

    checked = asyncio.run(image_providers.check_key(image_models.BFL, KEY))

    assert checked == KeyCheck(
        False, "Black Forest Labs refused this key. Check you copied all of it."
    )


def test_a_check_that_cant_reach_the_provider_says_so(apis: Apis) -> None:
    apis.on("https://", _json({"error": {"message": "overloaded"}}, 503))

    checked = asyncio.run(image_providers.check_key(image_models.BFL, KEY))

    assert checked == KeyCheck(
        False,
        "Atlas couldn't check the key: a problem on Black Forest Labs's side (HTTP 503).",
    )


@pytest.mark.parametrize("model", image_models.CHOICES, ids=lambda model: model.provider.id)
def test_the_stand_in_providers_make_a_picture_and_refuse_any_other_key(
    monkeypatch: pytest.MonkeyPatch, model: ImageModel
) -> None:
    stand_in = FakeImageProviders()
    monkeypatch.setattr(image_providers, "http_client", stand_in.client)
    monkeypatch.setattr(image_providers, "POLL_SECONDS", 0)

    made = asyncio.run(image_providers.make(model, GOOD_KEY, "A red fox in snow.", "1:1"))
    works = asyncio.run(image_providers.check_key(model.provider, GOOD_KEY))
    refused = asyncio.run(image_providers.check_key(model.provider, KEY))

    assert (made.content, made.media_type) == (picture(), "image/png")
    assert works.works and not refused.works
    assert refused.said == f"{model.provider.name} refused this key. Check you copied all of it."
