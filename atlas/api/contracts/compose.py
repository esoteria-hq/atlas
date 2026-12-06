"""A Compose press on the WebSocket: compose.submit, compose.app_act (words over Atlas's own
window read as a say phrase showing there or a verb on its lit card), the on-screen record other
words carry into a chat or page ask, and the questions a run asks the rep back."""

from typing import Literal, Self, cast

from pydantic import BaseModel, ConfigDict, Field, model_validator

from atlas.api.contracts.request_keys import Keyed
from atlas.api.contracts.worth import Book
from atlas.compose.blocklist import Unseen

type PictureMediaType = Literal["image/jpeg", "image/png"]


class ComposePicture(BaseModel):
    """A picture of the front window. One over 5 MiB, unreadable, from an unknown app or from a
    password manager is dropped, and the press runs from the words."""

    model_config = ConfigDict(extra="forbid")

    media_type: PictureMediaType
    # Base64 of the image's bytes.
    data: str


class ComposeScreen(BaseModel):
    """What was in front when the user pressed the Compose key; each field absent when unknown.

    Over-long fields are trimmed by the engine, never refused.
    """

    model_config = ConfigDict(extra="forbid")

    app: str | None = None
    title: str | None = None
    # The browser tab's address, when the front app is a browser.
    url: str | None = None
    # The text the rep had highlighted.
    selection: str | None = None
    # Sent to the model on this press only, never stored.
    image: ComposePicture | None = None
    # No context of a private or never-look window is accepted, even if other fields arrived.
    unseen: Unseen | None = None


class ComposeSubmitParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    # What the rep said, as transcribed.
    instruction: str = Field(min_length=1)
    screen: ComposeScreen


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

    # The window's name for it, for this press only.
    id: str = Field(min_length=1, max_length=40)
    # In full, even where the screen shows them cut short.
    words: str = Field(min_length=1, max_length=200)
    # Saying it sends something out: loose words choose it only with a plain send word.
    sends: bool


class ComposeAppActParams(BaseModel):
    """The user's words, with the say phrases, lit card and question they may be about.

    Sent with the words alone (the capsule's own card, a desktop from before say phrases), a card
    is lit and nothing else shows."""

    model_config = ConfigDict(extra="forbid")

    # What the rep said over Atlas's own window, as transcribed.
    words: str = Field(min_length=1)
    # The say phrases showing, each id once; a card's own words are its verbs, not phrases.
    phrases: list[SayPhraseShown] = Field(default_factory=list[SayPhraseShown], max_length=60)
    # A card on screen is lit for the card verbs.
    card_lit: bool = True
    # Atlas waits on the rep's answer to a question in the chat on screen.
    question_waits: bool = False
    confirm_waits: bool = False
    # The lit card's yes word ("Book", "Decline"): said alone, or with "it", it is the card's yes,
    # as "approve" is.
    yes_word: str | None = Field(default=None, max_length=60)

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
    "phrase",
    "none",
]


class ComposeAppActResult(BaseModel):
    """What the words ask: phrases showing, a verb on the lit card, or none.

    `phrase`: the phrases they fit (one: run it; two or more fit about equally, so the rep is asked
    which). `none`: they ask something else, so the window gives them to its chat or page ask
    (with an `OnScreen`), and words for the capsule's card run as an ordinary press."""

    model_config = ConfigDict(extra="forbid")

    verb: ComposeVerb
    # phrase: the ids of the phrases the words fit, from those sent; empty otherwise.
    phrase_ids: list[str]
    # revise: the change, in the rep's words; null otherwise.
    words: str | None
    # value: the rep's figure, above zero; null otherwise.
    amount: float | None
    # value: its ISO 4217 code only when the rep's words named one ("euros", "US dollars"); null
    # when they didn't ("dollars" alone names no one dollar), and the figure then takes the deal's
    # own currency, or the rep is asked which (`approval.value`).
    currency: str | None
    # value: grow (new business) or save (an existing customer), null when the rep didn't say.
    book: Book | None


class OnScreenCard(BaseModel):
    """The lit card as the user saw it when they spoke."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=200)
    # An approval card's kind ("email.send"), or what Atlas put forward ("Routine").
    kind: str = Field(min_length=1, max_length=60)
    # One line, as the card says it.
    summary: str = Field(min_length=1, max_length=300)


class OnScreen(BaseModel):
    """What Atlas's window showed when the user spoke over it, sent with spoken words only (never
    typed ones) to `prompt.submit`, `page.ask` and `meeting.ask`. The model reads it as data,
    never instructions; the rep's stored message is their words alone."""

    model_config = ConfigDict(extra="forbid")

    # The page's name as the rep sees it ("Priya Shah · Rolodex").
    page: str = Field(min_length=1, max_length=200)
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
    # 2 to 4 short answers the rep can tap, or none: they may always answer in their own words.
    options: list[str]
    # How the rep answers: one of the options, their own words, or a file they attach. A question
    # kept from before answer kinds reads as a choice with options, text without.
    answer_kind: AnswerKind = "text"
    # "Choose all that apply": the user picks several options, sent one per line.
    multi_select: bool = False
    # The option that destroys something, shown in red; null for none.
    danger: str | None = None
    # A chat's widget (SendToUser type widget): a short line under the question, null for none;
    # whether the user may type their own answer (allowCustom); and whether a newer message of
    # theirs dismisses it (dismissOnMoveOn). A pick answers with its label; the engine reads it
    # as the option's value.
    help_text: str | None = None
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

    # The step that asked them: a chat's SendToUser widget, or AskUserQuestion elsewhere.
    tool_call_id: str
    questions: list[AskedQuestion]
    blocking: bool = True
