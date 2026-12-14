"""The user's level, how much Atlas brings them from work it started itself and how proactive it is
in chat, a user setting in config.yaml's `bringing:` saved by `SetWritingFirst` and Settings' What
Atlas brings you, and the number of notifications a day it sets when the user gave none. It also
tells Atlas's runs the bar the user set (`harness/lessons_note.BAR` and `CHAT_BAR`)."""

import json
import logging
from typing import cast

from atlas import config
from atlas.config_proactivity import LEVEL_NOTIFICATIONS, Bringing, level_of

_DECISION_PROVIDERS = frozenset({"auto", "typesafe", "llm", "off"})


def level() -> Bringing:
    """config.yaml's `bringing:`; Balanced when it has none, or one that isn't a level (logged)."""
    given = config.setting("bringing")
    found = level_of(given)
    if found is None and given is not None:
        logging.getLogger(__name__).warning("config.yaml's bringing isn't a level: %r", given)
    return found or "balanced"


def chosen() -> Bringing | None:
    """The level the user saved; None when they never chose one (Balanced by default)."""
    return level_of(config.setting("bringing"))


def save_level(chosen: Bringing) -> None:
    """Save the user's level as config.yaml's `bringing:` line, the rest of the file as is."""
    config.save_line("bringing", json.dumps(chosen))


def save_decision_provider(provider: config.DecisionProvider) -> config.DecisionModel:
    """Persist `decision.provider` in profile `config.yaml`, preserving other `decision:` keys."""
    normalized = str(provider).strip().lower()
    if normalized not in _DECISION_PROVIDERS:
        raise ValueError(
            f"Unknown decision.provider {provider!r}: expected one of auto, typesafe, llm, off."
        )
    raw = config.setting("decision")
    existing: dict[str, object] = (
        dict(cast(dict[str, object], raw)) if isinstance(raw, dict) else {}
    )
    existing["provider"] = normalized
    config.save_value("decision", existing)
    return config.decision_model()


def card_valuation_choice() -> bool | None:
    """config.yaml's `card_valuation:` switch, or None when unset."""
    given = config.setting("card_valuation")
    return given if isinstance(given, bool) else None


def save_card_valuation(enabled: bool) -> None:
    """Save whether Atlas runs background dollar valuation on cards."""
    config.save_line("card_valuation", "true" if enabled else "false")


def automated_alerts() -> bool:
    """Whether automated problem alerts (CI, monitoring, security) wake Atlas without a standing
    check. False by default to keep noisy automated mail asleep."""
    given = config.setting("automated_alerts")
    return given if isinstance(given, bool) else False


def save_automated_alerts(enabled: bool) -> None:
    """Save whether automated problem alerts wake Atlas."""
    config.save_line("automated_alerts", "true" if enabled else "false")


def default_notifications_a_day() -> int:
    """The most notices a day when the user gave no number: their level's (Quiet 3, Eager 20),
    Balanced's `proactivity.daily_notifications`."""
    by_level = LEVEL_NOTIFICATIONS[level()]
    return config.proactivity_settings().daily_notifications if by_level is None else by_level


def notifications_a_day() -> int:
    """The most notices a day for cards Atlas brought unasked: the user's number
    (`writing_first.notifications_a_day`), else their level's default."""
    given = config.writing_first().notifications_a_day
    return default_notifications_a_day() if given is None else given
