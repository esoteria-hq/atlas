"""The end of the user's working day (.scratch/card-lifecycle/spec.md): `proactivity.rounds.
day_end_hour` in the user's saved time zone, the day the rounds use, by which every card Atlas
brought on its own that still needs the user ends and its results fade. With no time zone saved
Atlas can't tell when the user's evening is, so a card then lasts a whole day (`WITHOUT_A_ZONE`)
from when it began: never cut short in the middle of their day, never left more than a day. A card
that comes with less than `LEAST_IN_VIEW` of the day left belongs to the next working day, so it is
in front of the user for a while before it ends (live 2026-11-16, evals/noise: a draft made seven
minutes before the day's end went unanswered unseen)."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo

from atlas import config

WITHOUT_A_ZONE = 86400.0
# The least of a working day a card gets in front of the user before the day's end takes it.
LEAST_IN_VIEW = 2 * 3600.0


@dataclass(frozen=True)
class WorkingDay:
    zone: tzinfo | None
    # The hour the day ends on the user's wall clock, 24 for midnight.
    end_hour: int

    def end_after(self, moment: float) -> float:
        """When the working day `moment` falls in ends: that day's end, or the next day's for a
        moment at or after it, or less than `LEAST_IN_VIEW` before it."""
        if self.zone is None:
            return moment + WITHOUT_A_ZONE
        day = datetime.fromtimestamp(moment, self.zone).date()
        end = self._end_of(day)
        return end if moment <= end - LEAST_IN_VIEW else self._end_of(day + timedelta(days=1))

    def _end_of(self, day: date) -> float:
        # Added to the day's start on the wall clock, so it is the same hour across summer time.
        return (
            datetime.combine(day, time(), self.zone) + timedelta(hours=self.end_hour)
        ).timestamp()


def current() -> WorkingDay:
    """The user's working day as config.yaml says now."""
    return WorkingDay(config.rep_timezone(), config.proactivity_settings().rounds.day_end_hour)
