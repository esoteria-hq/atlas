"""The day's starters an empty new chat offers (`starters.today`;
.scratch/personal-suggestions/spec.md, decision 6): up to two things from the user's day, each with
the words that go in the chat box and where it came from, and up to four things to try, each a
short label and the start of a sentence the user finishes. Atlas writes them ahead; the read only
returns what is kept."""

from pydantic import BaseModel, ConfigDict

from atlas.api.contracts.page_suggestions import SuggestionIcon


class _Wire(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DayStarter(_Wire):
    icon: SuggestionIcon
    # What goes in the chat box, unsent: "Prep me for the 14:00 Acme renewal with Priya".
    words: str
    # Where it came from: "Dana is waiting on your reply".
    line: str


class TryStarter(_Wire):
    icon: SuggestionIcon
    # A few words starting with a verb: "Draft an investor update".
    label: str
    # The start of a sentence the user finishes: "Draft an investor update about ".
    starts: str


class StartersTodayParams(_Wire):
    pass


class StartersTodayResult(_Wire):
    # Up to two, each resting on a fact of the user's day that still stands.
    from_day: list[DayStarter]
    # Up to four.
    to_try: list[TryStarter]
    # Atlas has written starters for this day and for who the user is: a list it left empty is
    # one where nothing earned a starter.
    written: bool
    # Atlas is writing them now: read again shortly for them.
    preparing: bool
    # Seconds until Atlas may begin writing starters it owes (what is kept doesn't fit the day as
    # it is now, and the last call's interval or retry has yet to pass): read again then. None
    # while one is written, while those kept fit, and with the model off: none will come before
    # something changes.
    again_in: float | None = None
