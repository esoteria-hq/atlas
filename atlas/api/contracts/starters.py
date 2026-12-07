"""The day's starters an empty new chat offers (`starters.today`;
see `atlas.api.day_starters`): up to two things from the user's day, each with
the words that go in the chat box and where it came from, and up to four things to try, each a
short label and the start of a sentence the user finishes."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.page_suggestions import SuggestionIcon


class _Wire(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DayStarter(_Wire):
    icon: SuggestionIcon
    words: str = Field(
        description=(
            'What goes in the chat box, unsent: "Prep me for the 14:00 Acme renewal with Priya".'
        )
    )
    line: str = Field(description='Where it came from: "Dana is waiting on your reply".')


class TryStarter(_Wire):
    icon: SuggestionIcon
    label: str = Field(description='A few words starting with a verb: "Draft an investor update".')
    starts: str = Field(
        description=(
            'The start of a sentence the user finishes: "Draft an investor update about ".'
        )
    )


class StartersTodayParams(_Wire):
    pass


class StartersTodayResult(_Wire):
    from_day: list[DayStarter] = Field(
        description="Up to two, each resting on a fact of the user's day that still stands."
    )
    to_try: list[TryStarter] = Field(description="Up to four.")
    written: bool = Field(
        description=(
            "Atlas has written starters for this day and for who the user is: a list it "
            "left empty is one where nothing earned a starter."
        )
    )
    preparing: bool = Field(description="Atlas is writing them now: read again shortly for them.")
    again_in: float | None = Field(
        default=None,
        description=(
            "Seconds until Atlas may begin writing starters it owes (what is kept doesn't "
            "fit the day as it is now, and the last call's interval or retry has yet to "
            "pass): read again then. None while one is written, while those kept fit, and "
            "with the model off: none will come before something changes."
        ),
    )
