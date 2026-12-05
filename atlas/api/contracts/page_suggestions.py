"""What Atlas suggests the user ask on a page (.scratch/atlas-suggestions/spec.md,
.scratch/personal-suggestions/spec.md): the page as it asks (`page.suggest`), with its subject when
it is one thing, and each suggestion's icon, the few words said over the window and the whole
question it asks; and what the user was shown and picked of them, by the place they were shown in
(`suggestion.shown`, `suggestion.picked`)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

# The page-ask icons a suggestion may lead with: the store's `ICONS` (tests/api/
# test_page_suggestions.py holds the two to one list).
# The most lines a page sends for its suggestions, and the longest its title, a suggestion's label
# and the ask it picked may be: the window cuts what it sends to these.
MOST_PAGE_LINES = 80
LONGEST_PAGE_TITLE = 300
LONGEST_SUGGESTION_LABEL = 80
LONGEST_SUGGESTION_ASK = 500

type SuggestionIcon = Literal[
    "chat",
    "mail",
    "people",
    "cal",
    "clock",
    "flag",
    "check",
    "target",
    "research",
    "search",
    "doc",
    "file",
    "trend",
    "list",
]


class _Wire(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PageSuggestion(_Wire):
    icon: SuggestionIcon
    label: str = Field(
        description=(
            "At most 40 characters: the words said over the window, in quotes on the page."
        )
    )
    ask: str = Field(description="The whole question or request it asks.")


# What a page that is one thing is about: a meeting by its id, a Rolodex page by its path
# (people/priya-shah.md), a document by its id. `page.ask`'s `AskedPage` with a meeting, and
# without the old person screen's ids, which find nothing.
type PageSubjectKind = Literal["meeting", "rolodex", "document"]


class PageSubject(_Wire):
    kind: PageSubjectKind
    id: str = Field(min_length=1, max_length=200)


class SuggestedPage(_Wire):
    """What the page is and what it shows, as its ask sends it for the answer's ground."""

    kind: str = Field(
        min_length=1,
        max_length=60,
        description=(
            'What the page is, in a word or two: "person", "brief", "meeting", "people list".'
        ),
    )
    title: str = Field(max_length=LONGEST_PAGE_TITLE)
    lines: list[str] = Field(
        max_length=MOST_PAGE_LINES, description="What the page shows, in order, each line once."
    )
    subject: PageSubject | None = Field(
        default=None,
        description=(
            "The one thing the page is, which the engine looks up in its own store; none on a list."
        ),
    )


class PageSuggestParams(_Wire):
    page: SuggestedPage


class PageSuggestResult(_Wire):
    asks: list[PageSuggestion] = Field(
        description="Up to three; none when nothing on the page earns a suggestion."
    )


class SuggestionPlace(_Wire):
    """Where suggestions were shown: a page that is one thing by its subject (`kind` "meeting",
    "rolodex" or "document", `id` its id); a list page by its kind and title ("calendar",
    "November 2026"); or a place of its own with no id ("starters")."""

    kind: str = Field(min_length=1, max_length=60)
    id: str = Field(default="", max_length=300)


# A suggestion's label as shown: 40 characters (the store's `LABEL_CHARS`), with room to spare.
type SuggestionLabel = Annotated[str, Field(min_length=1, max_length=LONGEST_SUGGESTION_LABEL)]
# How the user picked a suggestion: its key clicked, or its words said over the window.
type SuggestionPickedBy = Literal["click", "voice"]


class SuggestionShownParams(Keyed):
    """The suggestions a place showed in one visit: sent once a visit, with each label shown."""

    place: SuggestionPlace
    labels: list[SuggestionLabel] = Field(min_length=1, max_length=6)


class SuggestionPickedParams(Keyed):
    """The suggestion the user picked in a place, and how."""

    place: SuggestionPlace
    label: SuggestionLabel
    ask: str = Field(
        min_length=1,
        max_length=LONGEST_SUGGESTION_ASK,
        description="The whole question or request it asked.",
    )
    how: SuggestionPickedBy


class SuggestionRecordedResult(_Wire):
    """Recorded; nothing to show."""
