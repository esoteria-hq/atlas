"""What Atlas's weekly reviews offer the user on a card, on the wire: a skill to save
(`skill.save`, `ApprovalCard.skill`) and a Lessons offer (`lessons.offer`, `ApprovalCard.offer`)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

type SkillAction = Literal["save", "update"]


class SkillSuggestion(BaseModel):
    """A skill the weekly skill review offers the user (`skill.save`): a new one from work they
    asked for again and again, or an update to one of their own they kept correcting. Nothing is
    saved until they press it."""

    model_config = ConfigDict(extra="forbid")

    action: SkillAction
    # The skill's name as it is saved: lowercase words joined by hyphens.
    name: str
    # Its one line on when to use it.
    description: str
    # The recipe, in markdown, as it is saved.
    body: str
    # Why it is offered, in the user's terms: the requests it saw, with their days.
    why: str


type LessonsOfferKind = Literal["stop_bringing", "send_without_asking", "still_want", "set_eager"]
type LessonsOfferTarget = Literal["preferences", "allow_automatically", "standing_checks", "level"]


class LessonsOffer(BaseModel):
    """One change the weekly Lessons review offers the user (`lessons.offer`), or the one-time
    offer to set Eager for a Preference that asks only for more (`set_eager`): what Atlas noticed
    and the exact words its yes writes or takes out. Nothing changes until they press it; Dismiss
    keeps things as they are, and the offer is never made again."""

    model_config = ConfigDict(extra="forbid")

    offer: LessonsOfferKind
    # What Atlas noticed and what the yes does, in one or two plain sentences.
    said: str
    # Where the yes writes, or what it takes the line out of: the level for `set_eager`.
    changes: LessonsOfferTarget
    # The exact words: the Preference or the Allow rule it adds, the user's line it takes out, or
    # the level it sets ("Eager").
    change: str
