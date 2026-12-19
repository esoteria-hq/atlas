"""The end of the user's working day, by which a card Atlas brought on its own that still needs
the user ends."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo

from atlas import config

WITHOUT_A_ZONE = 86400.0
LEAST_IN_VIEW = 2 * 3600.0
DEFAULT_DAY_END_HOUR = 20


@dataclass(frozen=True)
class WorkingDay:
    zone: tzinfo | None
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
    rounds = config.proactivity_settings().rounds
    end_hour = (
        rounds.day_end_hour if "day_end_hour" in rounds.model_fields_set else DEFAULT_DAY_END_HOUR
    )
    return WorkingDay(config.rep_timezone(), end_hour)
