"""Loads ~/.atlas/config.yaml (behaviour), config/models.yaml (model choices) and secrets.

Secrets come from the environment, which systemd fills from the server key file
(`/etc/atlas/keys.env`); nothing else here reads the environment.

The profile's config.yaml is optional; every key has a default. Besides `voice:`, it may name the
profile, which is sent as OpenAI's `prompt_cache_key`, and its cloud computer. It holds the rep's
time zone (from the computer whose own zone changed last), the name they gave in Account and their
business address (`atlas.business_address`), sizes prospect lists, sets how Atlas's Instantly
campaigns treat a reply, and tunes the Rolodex through RolodexSettings:

    profile: dana                # default: the OS user name, which on the server is `atlas-<name>`
    cloud_computer: http://10.0.1.23:8790   # default: none, so chat offers no browser
    timezone: America/New_York   # default: unknown, so the model is given UTC and told so
    rep_name: "Dana Whitfield"   # default: none, so Account shows their Atlas sign-in's name
    business_address: {"company": "Acme Inc", "address": "1 Main St"}  # default: none, so asked
    writing_first: {"hours": {"start": "09:00", "end": "20:00"}, "notifications_a_day": 3}
    bringing: "quiet"            # the user's level: quiet, balanced (default) or eager
    prospects:
      max_per_list: 1000         # the most people a prospect list holds
      page: 25                   # rows a prospect list shows at a time
    instantly:
      stop_on_reply: true        # Atlas's campaigns stop a person's follow-ups when they reply
    rolodex:
      reading_time: "21:00"      # the day's reading from then, on the user's clock
      first_fill_usd: 100        # what the first fill may spend in all; daily_usd: 5 a day after
    finance:
      providers:                 # each finance provider on or off; FINANCE_SWITCHES has defaults
        stripe: on
      quickbooks:
        sandbox: on              # Intuit's sandbox companies (development keys); default: off
      link:
        test: on                 # Link's test mode: test cards, nothing charged; default: off

The server's price list for the work Atlas supplies itself (`price_list:`, `price_list()`, with
the other settings of what the operator supplies a profile in `atlas.config_supplies`) gives
each unit dated entries of what the supplier charges Esoteria and what the rep pays:

    price_list:
      blitz_result:              # one record Blitz returns: a company, person, email or phone
        - dated: 2026-10-15
          supplier_cost_usd: 0.001
          rep_price_usd: 0.001
      instantly_mailbox_month:   # an Atlas mailbox a month (and instantly_domain_year, a domain a
        - dated: 2026-10-16      # year): a quote prices them by Instantly's own price check, this
          supplier_cost_usd: 10  # list adding its markup (rep price less supplier cost)
          rep_price_usd: 10

and token trials (`token_trials()`), changes to what the model is sent that are each off until
switched on, to be measured against the default with `atlas cost`:

    token_trials:
      task_note_definitions_in_prompt: on  # the Task note's field definitions move to the prompt

and the operator gives the Profile its Blitz share of Esoteria's one Blitz key (`blitz_share()`);
without it Atlas's own lookups aren't offered:

    blitz_share:
      requests_a_second: 1       # of Blitz's rate (each endpoint's: 10 a second on its Start plan)
      records_a_month: 20000     # of its monthly record allowance (200,000 on Start)

and the builder, as the profile's user, says when an invited guest's Free week's Model allowance
is used up (`model_allowance_used_up()`, `save_model_allowance`): while it holds, the engine makes
no model call and the model relay refuses a coding job's
(docs/adr/2026-11-25-the-builder-enforces-a-free-weeks-model-allowance.md):

    model_allowance_used_up: true  # default: false; lifted once they pay or it is raised
"""

import json
import logging
import math
import os
import pwd
import re
import tempfile
import zoneinfo
from dataclasses import dataclass
from datetime import datetime
from datetime import time as clock_time
from pathlib import Path
from typing import Any, cast

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from atlas import paths, time_zones
from atlas.apps import APPS
from atlas.config_file import load as _load
from atlas.config_file import section as _section
from atlas.config_proactivity import ProactivitySettings as ProactivitySettings
from atlas.config_proactivity import WritingFirst as WritingFirst
from atlas.config_supplies import MODEL_ALLOWANCE_USED_UP
from atlas.config_supplies import BlitzShare as BlitzShare
from atlas.config_supplies import PriceEntry as PriceEntry
from atlas.config_supplies import PriceList as PriceList
from atlas.config_supplies import RedditAccess as RedditAccess
from atlas.config_supplies import ResearchRate as ResearchRate
from atlas.config_supplies import UnitPrice as UnitPrice
from atlas.config_supplies import YouTubeQuota as YouTubeQuota
from atlas.config_supplies import blitz_share as blitz_share
from atlas.config_supplies import model_allowance_used_up as model_allowance_used_up
from atlas.config_supplies import price_list as price_list
from atlas.config_supplies import reddit_access as reddit_access
from atlas.config_supplies import research_rate as research_rate
from atlas.config_supplies import youtube_quota as youtube_quota
from atlas.config_text import one_line, replace_setting
from atlas.config_voice import SpeechToTextConfig as SpeechToTextConfig
from atlas.config_voice import speech_to_text as speech_to_text
from atlas.config_voice import voice_keyterms as voice_keyterms
from atlas.desktop_version import stable_version
from atlas.file_limits import FileReadingSettings
from atlas.model_settings import Effort as Effort
from atlas.model_settings import Efforts as Efforts
from atlas.model_settings import LanguageModelConfig as LanguageModelConfig
from atlas.model_settings import ReasoningSummary as ReasoningSummary
from atlas.model_settings import ReviewerModel as ReviewerModel
from atlas.model_settings import effort as _effort
from atlas.model_settings import reasoning_summary as _reasoning_summary
from atlas.native_connectors import NATIVE_CONNECTORS
from atlas.reading_settings import RolodexSettings as RolodexSettings


@dataclass(frozen=True)
class ProspectsConfig:
    """The most people a prospect list holds, and how many rows it shows at a time."""

    max_per_list: int
    page: int


def prospects() -> ProspectsConfig:
    """config.yaml's `prospects:`; a value missing or not a positive whole number is its
    default."""
    section = _section(_load(paths.config_file()), "prospects")
    return ProspectsConfig(
        max_per_list=_positive(section, "max_per_list", 1000),
        page=_positive(section, "page", 25),
    )


@dataclass(frozen=True)
class InstantlyConfig:
    """Whether the campaigns Atlas makes in Instantly stop a person's follow-ups when they
    reply; the rep's setting, never the model's."""

    stop_on_reply: bool


def instantly() -> InstantlyConfig:
    """config.yaml's `instantly:`; a value missing or not true or false is its default."""
    section = _section(_load(paths.config_file()), "instantly")
    stop_on_reply = section.get("stop_on_reply")
    return InstantlyConfig(
        stop_on_reply=stop_on_reply if isinstance(stop_on_reply, bool) else True,
    )


@dataclass(frozen=True)
class ClayConfig:
    """How often Atlas checks a research run in Clay, and how long it keeps checking before the
    run is called unknown (Clay keeps results about a day), in seconds."""

    poll_every: float
    give_up_after: float


def clay() -> ClayConfig:
    """config.yaml's `clay:`; each a number of seconds or words like `30s`, `5m`, `12h`. A value
    missing or not a positive time is its default: every 30 seconds, for 12 hours."""
    section = _section(_load(paths.config_file()), "clay")
    return ClayConfig(
        poll_every=_seconds(section, "poll_every", 30.0),
        give_up_after=_seconds(section, "give_up_after", 12 * 3600.0),
    )


# Each finance provider and whether it is on before config.yaml says, in the Finance shelf's
# order: the native connectors' (`atlas.native_connectors`), then the apps table's (Zoho Books).
FINANCE_SWITCHES = {
    **{c.id: c.finance_switch for c in NATIVE_CONNECTORS if c.finance_switch is not None},
    **{app.id: app.finance_switch for app in APPS if app.finance_switch is not None},
}


def finance_switched_on(provider: str) -> bool:
    """Whether config.yaml's `finance.providers` (over `FINANCE_SWITCHES`) has `provider` on; any
    provider that isn't a finance one is never switched, so always on. A value that isn't on or
    off is the default."""
    if provider not in FINANCE_SWITCHES:
        return True
    switches = _section(_section(_load(paths.config_file()), "finance"), "providers")
    switched = switches.get(provider)
    return switched if isinstance(switched, bool) else FINANCE_SWITCHES[provider]


def quickbooks_sandbox() -> bool:
    """Whether config.yaml's `finance.quickbooks.sandbox` connects QuickBooks to Intuit's sandbox
    companies, which Esoteria's development keys alone reach, rather than real ones (the
    default)."""
    sandbox = _section(_section(_load(paths.config_file()), "finance"), "quickbooks").get("sandbox")
    return sandbox is True


def link_test_mode() -> bool:
    """Whether config.yaml's `finance.link.test` makes every Link spend request in Link's test
    mode, which hands over test cards and charges nothing, rather than real ones (the default)."""
    test = _section(_section(_load(paths.config_file()), "finance"), "link").get("test")
    return test is True


def rolodex_settings() -> RolodexSettings:
    """config.yaml's `rolodex:` over the defaults; a limit that isn't a finite positive number, or
    a reading time that isn't HH:MM, raises ValueError."""
    section = _section(_load(paths.config_file()), "rolodex")
    defaults = RolodexSettings()
    for key in ("first_fill_usd", "daily_usd"):
        value = section.get(key, getattr(defaults, key))
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or not 0 < value < float("inf")
        ):
            raise ValueError(f"config.yaml rolodex.{key} must be a finite positive number")
    reading_time = str(section.get("reading_time", defaults.reading_time))
    try:
        clock_time.fromisoformat(reading_time)
    except ValueError as error:
        raise ValueError("config.yaml rolodex.reading_time must be HH:MM") from error
    return RolodexSettings(
        reading_time=reading_time,
        first_fill_usd=float(section.get("first_fill_usd", defaults.first_fill_usd)),
        daily_usd=float(section.get("daily_usd", defaults.daily_usd)),
    )


def language_model() -> LanguageModelConfig:
    """The model, its effort per task and its compression threshold from models.yaml's `llm:`;
    a bad effort raises."""
    llm = _section(_load(paths.models_file()), "llm")
    # Each task's effort, any of them overridden for the configured model under `models:`.
    defaults = _section(llm, "effort")
    effort = {**defaults, **_section(_section(defaults, "models"), str(llm["model"]))}
    return LanguageModelConfig(
        model=str(llm["model"]),
        effort=Efforts(
            run=_effort(effort, "run"),
            compression_summary=_effort(effort, "compression_summary"),
            memory_upkeep=_effort(effort, "memory_upkeep"),
            title=_effort(effort, "title"),
            rolodex=_effort(effort, "rolodex"),
            vision=_effort(effort, "vision"),
            reading=_effort({"reading": "low", **effort}, "reading"),
        ),
        compress_at_tokens=_compress_at(llm),
        reasoning_summary=_reasoning_summary(llm.get("reasoning_summary", "none")),
    )


# The video Subagents' model unless models.yaml names another: Grok Bot runs them on Gemini.
VIDEO_MODELS = {"watchVideo": "gemini-3.1-pro", "videoReview": "gemini-3.1-pro"}


def subagent_models() -> dict[str, str]:
    """The model each Subagent type runs on, models.yaml's `llm.subagents` (`executor: kimi-k3`);
    a type it doesn't name runs on `llm.model`, but the video types on `VIDEO_MODELS`
    (.scratch/grokbot-subagents/spec.md). An unlisted video model disables its type; another
    explicitly configured model needs an entry under `apis:` or this raises."""
    llm = _section(_load(paths.models_file()), "llm")
    named = {
        **VIDEO_MODELS,
        **{str(kind): str(model) for kind, model in _section(llm, "subagents").items()},
    }
    apis = _section(llm, "apis")
    if unknown := sorted(
        model for kind, model in named.items() if kind not in VIDEO_MODELS and model not in apis
    ):
        raise ValueError(
            f"No API configured for Subagent model {unknown[0]!r}: add it to llm.apis."
        )
    return {
        kind: model for kind, model in named.items() if kind not in VIDEO_MODELS or model in apis
    }


def reviewer_model() -> ReviewerModel:
    """Auto Review's own model and effort, models.yaml's `llm.reviewer`; a bad effort raises.
    Without that line (or either half of it) Auto Review runs on `llm.model` at low effort, so a
    models.yaml written before Auto Review, or one that switches only `model`, still starts."""
    llm = _section(_load(paths.models_file()), "llm")
    reviewer = {"model": llm["model"], "effort": "low", **_section(llm, "reviewer")}
    return ReviewerModel(model=str(reviewer["model"]), effort=_effort(reviewer, "effort"))


@dataclass(frozen=True)
class DecisionModel:
    """The Decision model in front of ambient work (models.yaml's `llm.decision`, TypeSafe's Jev):
    the model, the score at which a yes question counts and a stop question stops, and how long one
    decision may take before the change wakes Atlas anyway (.scratch/proactivity/spec.md)."""

    model: str = "jev-latest"
    yes_at: float = 0.3
    stop_at: float = 0.7
    within: float = 5.0

    @property
    def sure(self) -> float:
        """How sure a yes must be for the Decision model to be sure a change is a buyer's, about
        money or one the user asked to watch: it lifts a stop marked "sure"
        (`ambient_decision.LIFTED_BY`), and no lesson and no quiet card rests on such a change
        (`store.lesson_bounds`)."""
        return self.stop_at


def decision_model() -> DecisionModel:
    """models.yaml's `llm.decision`, each field defaulting when left out."""
    llm = _section(_load(paths.models_file()), "llm")
    given = _section(llm, "decision")
    default = DecisionModel()
    return DecisionModel(
        model=str(given.get("model", default.model)),
        yes_at=float(given.get("yes_at", default.yes_at)),
        stop_at=float(given.get("stop_at", default.stop_at)),
        within=float(given.get("within", default.within)),
    )


def _compress_at(llm: dict[str, Any]) -> int:
    """`compress_at_tokens`: one size for every model, or one per model with a `default`."""
    value = llm["compress_at_tokens"]
    if isinstance(value, dict):
        sizes = cast(dict[str, Any], value)
        model = str(llm["model"])
        value = sizes[model] if model in sizes else sizes["default"]
    return int(value)


def file_reading_settings() -> FileReadingSettings:
    """Positive parser limits; invalid configuration raises ValueError before parsing."""
    section = _section(_load(paths.config_file()), "file_reading")
    values: dict[str, Any] = {}
    for name, default in vars(FileReadingSettings()).items():
        value = section.get(name, default)
        kinds = int if isinstance(default, int) else int | float
        if (
            isinstance(value, bool)
            or not isinstance(value, kinds)
            or not math.isfinite(value)
            or value <= 0
        ):
            raise ValueError(f"config.yaml file_reading.{name} is {value!r}, not a positive number")
        values[name] = type(default)(value)
    return FileReadingSettings(**values)


def minimum_desktop_version() -> str:
    """The oldest desktop supported by this profile, from config.yaml's desktop.min_version."""
    value = _section(_load(paths.config_file()), "desktop").get("min_version", "0.0.0")
    if not isinstance(value, str):
        raise ValueError("config.yaml desktop.min_version must be a stable version, such as 0.5.0")
    stable_version(value)
    return value


# The name `atlas serve --profile` gave this process (`serve_as`); None in any other process.
_served_as: str | None = None


def serve_as(name: str) -> None:
    """Names this engine's profile as `atlas serve --profile` does, the name the gateway routes
    its links and sign-ins by, over any other (live 2026-11-07: a share link named the Mac's user
    and never opened)."""
    global _served_as
    _served_as = name


def profile_name() -> str:
    """This profile's name, the one the gateway routes its links and sign-ins by: the engine's
    `--profile` (`serve_as`); otherwise `profile:` in config.yaml; otherwise, on the server, the
    name its units give it (ATLAS_HOME `<profile homes>/<name>/.atlas`, as `--profile <name>`),
    never its Linux user's (`atlas-<name>`); otherwise the OS user name."""
    if _served_as:
        return _served_as
    configured = _load(paths.config_file()).get("profile")
    if configured:
        return str(configured)
    home = paths.atlas_home()
    if home == paths.profile_atlas_home(home.parent.name, paths.PROFILE_HOMES):
        return home.parent.name
    return pwd.getpwuid(os.getuid()).pw_name


def cloud_computer_address() -> str | None:
    """Where the rep's cloud computer's service listens (`cloud_computer:`); None if unnamed."""
    address = _load(paths.config_file()).get("cloud_computer")
    return str(address) if address else None


def has_cloud_computer() -> bool:
    """Whether the profile has a cloud computer: config.yaml names one, and its key is there."""
    return cloud_computer_address() is not None and paths.cloud_computer_key().is_file()


def rep_timezone() -> zoneinfo.ZoneInfo | None:
    """The rep's time zone, by its current name; None if unknown or no zone's name."""
    name = _load(paths.config_file()).get("timezone")
    current = time_zones.current_name(name) if isinstance(name, str) else None
    return zoneinfo.ZoneInfo(current) if current else None


def save_rep_timezone(name: str) -> str:
    """Save the rep's time zone as config.yaml's `timezone:` line, by its current name (Asia/Kolkata
    for Asia/Calcutta), which it returns; ValueError if `name` names no zone."""
    current = time_zones.current_name(name)
    if current is None:
        raise ValueError(f"{name!r} isn't an IANA time zone name, such as 'America/New_York'.")
    save_line("timezone", current)
    return current


def calendar_timezone() -> zoneinfo.ZoneInfo | None:
    """The zone the user's primary calendar is set to, as Atlas last read it from the calendar;
    None until read. It is shown beside the user's time zone, never used as their clock."""
    name = _load(paths.config_file()).get("calendar_timezone")
    current = time_zones.current_name(name) if isinstance(name, str) else None
    return zoneinfo.ZoneInfo(current) if current else None


def save_calendar_timezone(name: str) -> None:
    """Save the primary calendar's zone as config.yaml's `calendar_timezone:` line, by its current
    name; ValueError if `name` names no zone."""
    current = time_zones.current_name(name)
    if current is None:
        raise ValueError(f"{name!r} isn't an IANA time zone name, such as 'America/New_York'.")
    save_line("calendar_timezone", current)


def forget_calendar_timezone() -> None:
    """Drop the calendar's zone, as when the account it was read from is disconnected; the next
    calendar read keeps it again."""
    if calendar_timezone() is not None:
        save_line("calendar_timezone", "null")


def rep_name() -> str | None:
    """The name the rep saved in Account; None until they do."""
    name = _load(paths.config_file()).get("rep_name")
    return name.strip() or None if isinstance(name, str) else None


def save_rep_name(name: str) -> None:
    """Save the user's name as config.yaml's `rep_name:` line, written so any character keeps."""
    save_value("rep_name", name)


def save_cloud_computer_address(address: str) -> None:
    """Save where the rep's cloud computer listens as config.yaml's `cloud_computer:` line;
    ValueError unless it is an http address."""
    if not re.fullmatch(r"http://[A-Za-z0-9.\-\[\]:]+", address):
        raise ValueError(f"{address!r} isn't an address such as 'http://10.0.1.23:8790'.")
    save_line("cloud_computer", address)


def setting(name: str) -> object:
    """config.yaml's top-level `name:` as written (a rep setting a sibling module owns, such as
    `atlas.business_address`); None when it has none."""
    return _load(paths.config_file()).get(name)


def save_value(name: str, value: object) -> None:
    """Save `value` (text the user typed among it) as config.yaml's `name:` line, written by YAML
    itself so it reads back as it was, whatever characters it holds."""
    save_line(name, one_line(value))


def save_line(name: str, value: str) -> None:
    """Write config.yaml's complete `name:` setting, replacing any block value too.
    Other settings and comments stay as written; the file is replaced atomically only on change.
    A setting that would leave the file unreadable is refused (ValueError), and nothing written:
    every read of the settings would fail after it."""
    path = paths.config_file()
    text = path.read_text() if path.is_file() else ""
    try:
        updated = replace_setting(text, name, value)
    except yaml.YAMLError as error:
        raise ValueError(f"config.yaml's {name} wasn't saved: it can't be read back.") from error
    if updated != text:
        _replace_file(path, updated)


def save_model_allowance(*, used_up: bool) -> None:
    """The builder's word on this profile's Model allowance (`model_allowance_used_up`), written
    as the profile's user (`atlas model-allowance`)."""
    save_line(MODEL_ALLOWANCE_USED_UP, "true" if used_up else "false")


# A no-account public source on until the user switches it off, as Grok Bot's no-account search
# tools are (docs/adr/2026-11-07-hacker-news-starts-on.md); every other source starts off.
_ON_UNTIL_SWITCHED_OFF = frozenset({"hacker_news"})


def public_research_enabled(source: str) -> bool:
    """A Profile-local public source switch: Hacker News on unless switched off, every other
    source off unless switched on."""
    switch = _load(paths.config_file()).get("research_" + source)
    return switch is True or (switch is None and source in _ON_UNTIL_SWITCHED_OFF)


def save_public_research(source: str, enabled: bool) -> None:
    """Save a supported public source switch without creating an account or secret."""
    if source not in {"hacker_news", "polymarket"}:
        raise ValueError("Unsupported public research source.")
    save_line("research_" + source, "true" if enabled else "false")


def secret(name: str) -> str | None:
    from atlas.credential_values import remember

    value = os.environ.get(name) or None
    remember(value)
    return value


def calendar_connection() -> str | None:
    value = _load(paths.config_file()).get("calendar_connection")
    return value if isinstance(value, str) else None


def save_calendar_connection(connection_id: str) -> None:
    path = paths.config_file()
    text = path.read_text() if path.is_file() else ""
    # Connection identifiers are engine-issued hexadecimal UUIDs.
    if not re.fullmatch(r"[a-f0-9-]{32,36}", connection_id):
        raise ValueError("Invalid calendar connection.")
    line = f"calendar_connection: {connection_id}"
    pattern = re.compile(r"^calendar_connection:.*$", re.MULTILINE)
    updated = (
        pattern.sub(lambda _: line, text, count=1)
        if pattern.search(text)
        else (text + ("\n" if text and not text.endswith("\n") else "") + line + "\n")
    )
    if updated != text:
        _replace_file(path, updated)


def _replace_file(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as temporary:
        temporary.write(text)
    Path(temporary.name).replace(path)


_UNITS = {"s": 1.0, "m": 60.0, "h": 3600.0}


def _seconds(section: dict[str, Any], name: str, default: float) -> float:
    value = section.get(name)
    if isinstance(value, str) and value.strip()[-1:].lower() in _UNITS:
        number, unit = value.strip()[:-1], _UNITS[value.strip()[-1].lower()]
        try:
            value = float(number) * unit
        except ValueError:
            return default
    if isinstance(value, int | float) and not isinstance(value, bool) and value > 0:
        return float(value)
    return default


def _positive(section: dict[str, Any], name: str, default: int) -> int:
    value = section.get(name)
    return (
        value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else default
    )


class ExecutionPolicy(BaseModel):
    """Initial finite task limits, configurable under execution: in config.yaml."""

    model_config = ConfigDict(extra="forbid")
    tavily_credit_usd: float = Field(default=0.008, gt=0, le=10)
    tavily_credit_date: str = "2026-10-11"
    perplexity_monitor_run_usd: float = Field(default=0.001, gt=0, le=10)
    perplexity_search_usd: float = Field(default=0.001, gt=0, le=10)
    perplexity_price_date: str = "2026-11-25"
    active_children: int = Field(default=3, ge=1, le=10)
    children_per_task: int = Field(default=12, ge=1, le=100)
    delegation_depth: int = Field(default=1, ge=1, le=3)
    iterations: int = Field(default=90, ge=1, le=500)
    # Hermes's long-task guards, as
    # docs/adr/2026-10-14-long-tasks-are-guarded-as-hermes-guards-them.md sets them out: main
    # model calls since the rep's latest direction before a Check-in, and a Subagent's own limit
    # before it reports back.
    check_in_calls: int = Field(default=500, ge=1, le=10_000)
    subagent_calls: int = Field(default=250, ge=1, le=10_000)
    # How long a Subagent started with run_in_background false is waited for before its result
    # comes as a message instead (.scratch/grokbot-subagents/spec.md).
    subagent_wait_seconds: float = Field(default=300, gt=0, le=1800)
    # Hermes's loop guardrails: a note from the 2nd identical result or failure, refusal after
    # the 5th; one tool failing with different arguments, a note at the 3rd failure, set aside
    # after the 8th; and its cap on web searches per run (one execution quantum).
    repeat_warn_after: int = Field(default=2, ge=1, le=100)
    repeat_refuse_after: int = Field(default=5, ge=1, le=100)
    tool_failure_warn_after: int = Field(default=3, ge=1, le=100)
    tool_failure_stop_after: int = Field(default=8, ge=1, le=100)
    web_searches_per_run: int = Field(default=50, ge=1, le=500)
    # A session's Notepad, all its pages together
    # (docs/adr/2026-10-14-the-notepad-lives-on-the-server.md).
    notepad_bytes: int = Field(default=1_000_000, ge=1, le=10_000_000)
    # The tries a task's model call gets while its Model API is busy or failing (429, 5xx, no
    # answer or a stalled one), about 5 s apart and doubling, each wait jittered and never shorter
    # than the API asked (Retry-After), all within `model_retry_seconds` of the first failure:
    # then a chat pauses as stuck, and Atlas's own work waits the outage out for up to a day
    # (`task_progress.defer`).
    model_api_attempts: int = Field(default=6, ge=1, le=10)
    model_retry_seconds: float = Field(default=300, ge=0, le=3600)
    # A model call's own limits: seconds to connect; from sending until the model starts its
    # answer (its first reasoning or words), a deadline keep-alive lines don't move; between any
    # two events or keep-alive lines after that; and how long a model may think in silence. A
    # call past one fails as worth trying again. DeepSeek and Kimi stream their thinking, so
    # silence there is a stall at the idle limit; OpenAI keeps its reasoning to itself (summaries
    # come now and then, or never once refused), so while it reasons it may stay quiet for the
    # thinking limit. Grok Bot's live deadlines are 150 s to begin and 90 s idle
    # (`sand_stream_deadline_config`, atlas-studies grokbot changelog/trace-D.md:57); Hermes
    # waits 180 s for a stream's first chunk and up to 600 s for reasoning models.
    model_connect_seconds: float = Field(default=10, gt=0, le=120)
    model_first_token_seconds: float = Field(default=150, gt=0, le=1800)
    model_idle_seconds: float = Field(default=90, gt=0, le=1800)
    model_thinking_seconds: float = Field(default=600, gt=0, le=1800)
    compression_attempts: int = Field(default=3, ge=1, le=5)
    compression_retry_seconds: float = Field(default=1, ge=0, le=30)
    active_tasks: int = Field(default=8, ge=1, le=32)
    queued_tasks: int = Field(default=100, ge=1, le=1000)


# Changes to what the model is sent, each off until config.yaml's `token_trials:` switches it on.
TOKEN_TRIALS = (
    "task_note_definitions_in_prompt",
    "browser_history_compaction",
)


def token_trials() -> frozenset[str]:
    """The token trials config.yaml switches on; a name that isn't one of `TOKEN_TRIALS` is
    ignored, and so is any value but on."""
    switches = _section(_load(paths.config_file()), "token_trials")
    return frozenset(name for name in TOKEN_TRIALS if switches.get(name) is True)


def execution_policy() -> ExecutionPolicy:
    section = _section(_load(paths.config_file()), "execution")
    # Retired dollar caps in existing profiles are ignored, not restored on upgrade.
    settings = {k: v for k, v in section.items() if k not in {"task_usd", "profile_day_usd"}}
    return ExecutionPolicy.model_validate(settings)


class CloudCapabilities(BaseModel):
    """Bounded capability defaults under cloud_capabilities: in config.yaml."""

    model_config = ConfigDict(extra="forbid")
    file_bytes: int = Field(default=50_000_000, ge=1, le=50_000_000)
    published_bytes: int = Field(default=2 * 1024**3, ge=1, le=100 * 1024**3)
    project_bytes: int = Field(default=10 * 1024**3, ge=1, le=100 * 1024**3)
    free_bytes: int = Field(default=1024**3, ge=1)
    command_seconds: int = Field(default=3600, ge=1, le=3600)
    recording_seconds: int = Field(default=120, ge=1, le=120)


def cloud_capabilities() -> CloudCapabilities:
    return CloudCapabilities.model_validate(
        _section(_load(paths.config_file()), "cloud_capabilities")
    )


def skill_roots() -> tuple[Path, ...]:
    """Explicit engine-readable extra skill roots; relative paths belong to the profile."""
    raw: object = _section(_load(paths.config_file()), "skills").get("external_dirs", [])
    if not isinstance(raw, list):
        raise ValueError("skills.external_dirs must be a bounded list of directories.")
    entries = cast(list[object], raw)
    if len(entries) > 16 or not all(isinstance(r, str) for r in entries):
        raise ValueError("skills.external_dirs must be a bounded list of directories.")
    return tuple(
        p if p.is_absolute() else paths.atlas_home() / p
        for p in (Path(r).expanduser() for r in cast(list[str], entries))
    )


# The key file's name for each model API's key; `harness.model_apis` serves the APIs.
API_KEYS = {
    "openai": "OPENAI_API_KEY",
    "kimi": "MOONSHOT_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "gemini": "GEMINI_API_KEY",
}


def image_model() -> str | None:
    """The model pictures are made with, models.yaml's `images.model`; None without one."""
    model = _section(_load(paths.models_file()), "images").get("model")
    return model if isinstance(model, str) and model else None


# The voice a memo is spoken in when models.yaml names none: an Aura-2 English voice.
DEFAULT_SPEECH_VOICE = "aura-2-thalia-en"


def speech_voice() -> str:
    """The Deepgram voice voice memos are spoken in, models.yaml's `tts.voice`."""
    voice = _section(_load(paths.models_file()), "tts").get("voice")
    return voice if isinstance(voice, str) and voice else DEFAULT_SPEECH_VOICE


def watches_videos() -> bool:
    """Whether the key file holds the key of each video Subagent type's model: without it, the
    types aren't offered and the main agent is told Atlas can't watch videos yet."""
    models = subagent_models()
    return all(
        kind in models and secret(API_KEYS.get(model_api(models[kind]), ""))
        for kind in VIDEO_MODELS
    )


def model_api(model: str) -> str:
    """The name of the API that serves `model`, from models.yaml's `llm.apis`; a model it doesn't
    list raises."""
    apis = _section(_section(_load(paths.models_file()), "llm"), "apis")
    api = apis.get(model)
    if not isinstance(api, str):
        raise ValueError(f"No API configured for model {model!r}: add it to llm.apis.")
    return api


def model_input_budget(model: str) -> int:
    """The route's conservative total token operating budget, before output reservation."""
    defaults = {"gpt-6-luna": 512_000, "gpt-5.6-luna": 512_000}
    routes = _section(_section(_load(paths.models_file()), "llm"), "request_budgets")
    if model not in defaults and model not in routes:
        raise ValueError(f"No request budget configured for model {model!r}.")
    value = routes.get(model, defaults.get(model))
    if isinstance(value, bool) or not isinstance(value, int) or value <= 32_000:
        raise ValueError("Model request budget must be an integer greater than 32,000 tokens.")
    return value


def brief_morning_time() -> str:
    """The configured local morning delivery time; defaults to 06:00."""
    value = _load(paths.config_file()).get("brief_morning_time", "06:00")
    from datetime import time

    try:
        parsed = time.fromisoformat(str(value))
        if parsed.tzinfo is None and len(str(value)) == 5:
            return str(value)
    except ValueError:
        pass
    return "06:00"


def save_brief_morning_time(value: str) -> None:
    """Persist local HH:mm as text, without YAML interpreting it as a numeric scalar."""
    save_line("brief_morning_time", json.dumps(value))


def proactivity_settings() -> ProactivitySettings:
    """config.yaml's `proactivity:` over the defaults, read on every call so a change needs no
    restart; an unknown key or a value out of range raises ValidationError."""
    return ProactivitySettings.model_validate(_section(_load(paths.config_file()), "proactivity"))


def writing_first() -> WritingFirst:
    """config.yaml's `writing_first:`, the user's word on Atlas writing to them first, read on
    every call. A part that isn't valid (hours edited by hand to start and end together) counts as
    not given, and is logged: a bad value must not hold every notice."""
    given: object = setting("writing_first") or {}
    try:
        return WritingFirst.model_validate(given)
    except ValidationError:
        logging.getLogger(__name__).warning("config.yaml's writing_first is invalid in part")
    if not isinstance(given, dict):
        return WritingFirst()
    kept: dict[str, object] = {}
    for name, value in cast(dict[str, object], given).items():
        try:
            kept |= WritingFirst.model_validate({name: value}).model_dump(include={name})
        except ValidationError:
            continue
    return WritingFirst.model_validate(kept)


def save_writing_first(value: WritingFirst) -> None:
    """Save the user's word as config.yaml's `writing_first:` line, the rest of the file as is."""
    save_line("writing_first", json.dumps(value.saved()))


def may_write_first(now: float) -> bool:
    """Whether the user's hours let Atlas write to them first at `now`, on their clock; always
    until their time zone is known, as the engine's clock is someone else's day (the rounds wait
    for it too)."""
    zone = rep_timezone()
    return zone is None or writing_first().allows(datetime.fromtimestamp(now, zone).time())
