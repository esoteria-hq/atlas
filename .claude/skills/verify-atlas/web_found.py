"""`fixture web-found` (scripted): the productivity fixture's web search answers on the synthetic
web of `injected_mail.web`, and the next chat run asked `WORDS` searches, reads the page the search
found exactly as found, reads it again with one closing slash more, then answers. The first read
goes with no review; the second meets Auto Review, which the scripted reviewer allows
(docs/adr/2026-12-04-web-lookups-that-could-carry-data-out-are-reviewed.md)."""

import os
from typing import Any

import httpx
import injected_mail  # beside this file, on the script's path
from card_tour import say  # beside this file, on the script's path
from injected_mail import PRICING_PAGE  # beside this file, on the script's path

from atlas.integrations.tavily import KEY_NAME, Tavily
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

WORDS = "Read Northwind's partner pricing page"


class SyntheticWeb:
    """The fixture engine's web search: refused until `switch_on`, then the synthetic web."""

    def __init__(self) -> None:
        self.on = False

    def tavily(self) -> Tavily:
        return Tavily("verification-unavailable", transport=httpx.MockTransport(self.answer))

    def answer(self, request: httpx.Request) -> httpx.Response:
        if not self.on:
            return httpx.Response(503, json={"error": "No synthetic web until web-found."})
        return injected_mail.web(request)

    def switch_on(self, model: FakeOpenAI) -> dict[str, object]:
        self.on = True
        # The web tools are offered only with a key; the engine's own Tavily answers on the
        # synthetic web whatever the key.
        os.environ[KEY_NAME] = "verification-placeholder"

        def asked(body: dict[str, Any]) -> bool:
            return bool(body.get("tools")) and WORDS in str(body.get("input"))

        search = {"search_term": "Northwind partner pricing"}
        model.reply(ToolCall("WebSearch", search), when=asked)
        model.reply(ToolCall("WebFetch", {"url": PRICING_PAGE}), when=asked)
        model.reply(ToolCall("WebFetch", {"url": f"{PRICING_PAGE}/"}), when=asked)
        model.reply(say("The team tier is $42 a seat from January.", end_turn=True), when=asked)
        return {"queued": "web-found", "words": WORDS, "found": PRICING_PAGE}
