"""Asking about a Rolodex page or a document: the page, the question, and its kept answers.

A meeting's page asks through `meeting.ask` (contracts/meetings.py); these take the same shapes.
"""

from typing import Literal

from pydantic import Field

from atlas.api.contracts.compose import OnScreen
from atlas.api.contracts.meetings import AnsweredAsk, Wire
from atlas.api.contracts.request_keys import Keyed

type PageAskKind = Literal["person", "document", "rolodex"]


class AskedPage(Wire):
    """The page the ask box is on: a Rolodex page by its path (people/priya-shah.md), a document
    (a brief) by id, or the old person screen's Rolodex id, which finds no page now."""

    kind: PageAskKind
    id: str = Field(min_length=1, max_length=200)


class PageParams(Wire):
    page: AskedPage


class PageAskParams(Keyed, PageParams):
    text: str = Field(min_length=1, max_length=32000)
    # Said over Atlas's window, not typed: what the window showed.
    on_screen: OnScreen | None = None


class PageAnswerResult(Wire):
    text: str
    status: Literal["complete", "streaming"] = "complete"
    session_id: str | None = None
    task_id: str | None = None


class PageHistoryResult(Wire):
    asks: list[AnsweredAsk]
    session_id: str | None = None
