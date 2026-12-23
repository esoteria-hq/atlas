"""A Compose press on the WebSocket: compose.submit, compose.app_act (words over Atlas's own
window read as a say phrase showing there or a verb on its lit card), the on-screen record other
words carry into a chat or page ask, and the questions a run asks the user back."""

from typing import Literal, Self, cast

from pydantic import BaseModel, ConfigDict, Field, model_validator

from atlas.api.contracts.request_keys import Keyed
from atlas.api.contracts.worth import Book
from atlas.compose.blocklist import Unseen

# The most say phrases one reading takes, and the longest each, the page name and the lit card's
# kind and summary may be: the window cuts what it sends to these.
MOST_PHRASES = 60
LONGEST_PHRASE = 200
LONGEST_PAGE_NAME = 200
LONGEST_CARD_KIND = 60
LONGEST_CARD_SUMMARY = 300

type PictureMediaType = Literal["image/jpeg", "image/png"]


class ComposePicture(BaseModel):
    """A picture of the front window. One over 5 MiB, unreadable, from an unknown app or from a
    password manager is dropped, and the press runs from the words."""

    model_config = ConfigDict(extra="forbid")

    media_type: PictureMediaType
    data: str = Field(description="Base64 of the image's bytes.")


class ComposeScreen(BaseModel):
    """What was in front when the user pressed the Compose key; each field absent when unknown.

    Over-long fields are trimmed by the engine, never refused.
    """

    model_config = ConfigDict(extra="forbid")

    app: str | None = None
    title: str | None = None
    url: str | None = Field(
        default=None, description="The browser tab's address, when the front app is a browser."
    )
    selection: str | None = Field(default=None, description="The text the user had highlighted.")
    image: ComposePicture | None = Field(
        default=None, description="Sent to the model on this press only, never stored."
    )
    unseen: Unseen | None = Field(
        default=None,
        description=(
            "No context of a private or never-look window is accepted, even if other "
            "fields arrived."
        ),
    )


class ComposeWindow(BaseModel):
    """Native identity of the captured window for the lifetime of this desktop press only."""

    model_config = ConfigDict(extra="forbid")

    pid: int = Field(strict=True, gt=0, le=2147483647)
    window_id: int = Field(strict=True, gt=0, le=4294967295)
    bundle_id: str = Field(min_length=1, max_length=256, pattern=r"^[A-Za-z0-9.-]+$")


class ComposeSubmitParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    instruction: str = Field(min_length=1, description="What the user said, as transcribed.")
    screen: ComposeScreen
    front_window: ComposeWindow | None = None
    device_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=256,
        description=(
            "The desktop that captured this press. Without it no app or screen control is "
            "available."
        ),
    )


class ComposeSubmitResult(BaseModel):
    """The user's words are stored in their Compose session; the run's events follow this answer
    on this socket, which is attached to the session."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["streaming"]
    session_id: str
    message_id: int
    epoch: str
    latest_seq: int


class SayPhraseShown(BaseModel):
    """A say phrase showing in Atlas's window as the user spoke, which their words may mean."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(
        min_length=1, max_length=40, description="The window's name for it, for this press only."
    )
    words: str = Field(
        min_length=1,
        max_length=LONGEST_PHRASE,
        description="In full, even where the screen shows them cut short.",
    )
    sends: bool = Field(
        description=(
            "Saying it sends something out: loose words choose it only with a plain send word."
        )
    )


class ComposeReleaseParams(BaseModel):
    """The Mac locks, sleeps or signs out: the last press lets go of it, and every permission or
    action on the computer it left waiting is withdrawn."""

    model_config = ConfigDict(extra="forbid")


class ComposeReleaseResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    released: bool = Field(description="Whether this connection had a press to let go of.")


class ComposeAppActParams(BaseModel):
    """The user's words, with the say phrases, lit card and question they may be about.

    Sent with the words alone (the capsule's own card), a card is lit and nothing else shows."""

    model_config = ConfigDict(extra="forbid")

    words: str = Field(
        min_length=1, description="What the user said over Atlas's own window, as transcribed."
    )
    phrases: list[SayPhraseShown] = Field(
        default_factory=list[SayPhraseShown],
        max_length=MOST_PHRASES,
        description=(
            "The say phrases showing, each id once; a card's own words are its verbs, not phrases."
        ),
    )
    card_lit: bool = Field(default=True, description="A card on screen is lit for the card verbs.")
    question_waits: bool = Field(
        default=False,
        description="Atlas waits on the user's answer to a question in the chat on screen.",
    )
    confirm_waits: bool = False
    yes_word: str | None = Field(
        default=None,
        max_length=60,
        description=(
            'The lit card\'s yes word ("Book", "Decline"): said alone, or with "it", it is '
            'the card\'s yes, as "approve" is.'
        ),
    )

    @model_validator(mode="after")
    def ids_once(self) -> Self:
        if len({phrase.id for phrase in self.phrases}) < len(self.phrases):
            raise ValueError("Name each phrase once.")
        return self


type ComposeVerb = Literal[
    "approve",
    "confirm",
    "cancel",
    "not_now",
    "dismiss",
    "revise",
    "next",
    "value",
    "forget_figure",
    "phrase",
    "none",
]


class ComposeAppActResult(BaseModel):
    """What the words ask: phrases showing, a verb on the lit card, or none.

    `phrase`: the phrases they fit (one: run it; two or more fit about equally, so the user is asked
    which). `forget_figure`: the user takes back their own figure for the lit card
    (`approval.value` with no amount). `none`: they ask something else, so the window gives them
    to its chat or page ask (with an `OnScreen`), and words for the capsule's card run as an
    ordinary press."""

    model_config = ConfigDict(extra="forbid")

    verb: ComposeVerb
    phrase_ids: list[str] = Field(
        description=(
            "phrase: the ids of the phrases the words fit, from those sent; empty otherwise."
        ),
    )
    words: str | None = Field(
        description="revise: the change, in the user's words; null otherwise."
    )
    amount: float | None = Field(
        description="value: the user's figure, above zero; null otherwise."
    )
    currency: str | None = Field(
        description=(
            'value: its ISO 4217 code only when the user\'s words named one ("euros", "US '
            'dollars"); null when they didn\'t ("dollars" alone names no one dollar), and the '
            "figure then takes the deal's own currency, or the user is asked which "
            "(`approval.value`)."
        )
    )
    book: Book | None = Field(
        description=(
            "value: grow (new business) or save (an existing customer), null when the user "
            "didn't say."
        )
    )


class OnScreenCard(BaseModel):
    """The lit card as the user saw it when they spoke."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=200)
    kind: str = Field(
        min_length=1,
        max_length=LONGEST_CARD_KIND,
        description=(
            'An approval card\'s kind ("email.send"), or what Atlas put forward ("Routine").'
        ),
    )
    summary: str = Field(
        min_length=1, max_length=LONGEST_CARD_SUMMARY, description="One line, as the card says it."
    )


class OnScreen(BaseModel):
    """What Atlas's window showed when the user spoke over it, sent with spoken words only (never
    typed ones) to `prompt.submit`, `page.ask` and `meeting.ask`. The model reads it as data,
    never instructions; the user's stored message is their words alone."""

    model_config = ConfigDict(extra="forbid")

    page: str = Field(
        min_length=1,
        max_length=LONGEST_PAGE_NAME,
        description='The page\'s name as the user sees it ("Priya Shah · Rolodex").',
    )
    card: OnScreenCard | None = None


type QuestionOptionStyle = Literal["default", "primary", "danger"]


class QuestionOptionDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str | None = None
    style: QuestionOptionStyle = "default"


type QuestionPresentation = Literal["question", "widget"]
type AnswerKind = Literal["choice", "text", "file"]


class AskedQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str
    options: list[str] = Field(
        description=(
            "2 to 4 short answers the user can tap, or none: they may always answer in their own "
            "words."
        )
    )
    answer_kind: AnswerKind = Field(
        default="text",
        description=(
            "How the user answers: one of the options, their own words, or a file they attach. A "
            "question kept from before answer kinds reads as a choice with options, text "
            "without."
        ),
    )
    multi_select: bool = Field(
        default=False,
        description='"Choose all that apply": the user picks several options, sent one per line.',
    )
    danger: str | None = Field(
        default=None, description="The option that destroys something, shown in red; null for none."
    )
    help_text: str | None = Field(
        default=None,
        description=(
            "A chat's widget (SendToUser type widget): a short line under the question, null for "
            "none; whether the user may type their own answer (allowCustom); and whether a newer "
            "message of theirs dismisses it (dismissOnMoveOn). A pick answers with its label; "
            "the engine reads it as the option's value."
        ),
    )
    allow_custom: bool = True
    dismiss_on_move_on: bool = False
    option_details: dict[str, QuestionOptionDetails] = Field(default_factory=dict)
    presentation: QuestionPresentation = "question"

    @model_validator(mode="before")
    @classmethod
    def kind_from_options(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        kept = cast(dict[str, object], data)
        if "answer_kind" in kept:
            return kept
        return {**kept, "answer_kind": "choice" if kept.get("options") else "text"}


class QuestionsAskedPayload(BaseModel):
    """Atlas asked the user back (1 to 3 questions) and its run ends; the user's answer is their
    next press."""

    model_config = ConfigDict(extra="forbid")

    tool_call_id: str = Field(
        description=(
            "The step that asked them: a chat's SendToUser widget, or AskUserQuestion elsewhere."
        )
    )
    questions: list[AskedQuestion]
    blocking: bool = True
