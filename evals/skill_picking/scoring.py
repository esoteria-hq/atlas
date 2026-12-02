"""Whether a chat loaded the skill its request needs before it did the work: lookups first are
fine (`passed`), and the stricter count before any lookup is kept beside it (`first_passed`)."""

from typing import Any

from atlas.store.question_steps import WIDGET

type Json = dict[str, Any]

# Steps that are not work on the request: the Status line, a reaction to the message, and a
# message that doesn't end the turn ("On it, pulling the deals now").
SPEAKING = frozenset({"SetStatus", "ReactToMessage", "SendToUser"})
# Reads before the work: the user's own records (people and companies, memory, mail, the
# calendar) and the public web. The run answers them as a fresh profile would, with nothing found,
# and carries on.
READS = frozenset(
    {
        "SearchRolodex",
        "ReadRolodexFile",
        "RecallMemory",
        "SearchEmailThreads",
        "ReadEmailThread",
        "ListCalendarEvents",
        "WebSearch",
        "WebFetch",
    }
)
# Asking what a connected app's tools are: a read too, whose real answer names the app's guide
# (`discovery_tools._guide`, `apps_api`'s `usage_guides`).
DISCOVERY = frozenset({"GetDynamicTools", "SearchAppActions"})
# Asking which apps are connected: a read too, answered with the case's apps.
STATUS = frozenset({"GetConnectorStatus"})
# What a chat may do before the skill and still pass: none of it is work on the request.
LOOKUPS = READS | DISCOVERY | STATUS


def is_work(name: str, arguments: Json) -> bool:
    """Whether a step is work on the request, or ends the turn, rather than a `Skill` call, a
    read or speaking: a SendToUser ends the turn with `end_turn` or a question widget, as the
    chat's."""
    if name == "SendToUser":
        return arguments.get("end_turn") is True or arguments.get("type") == WIDGET
    return name not in SPEAKING | LOOKUPS and name != "Skill"


def score(case: Json, steps: list[tuple[str, Json]]) -> Json:
    """The case's result from the steps the model took, in order, up to its first work step
    (`is_work`; or its reply): passed when one of `case["expected"]` was loaded by name before
    it, and first_passed when that was before any read too. A query, another skill loaded and
    the step that ended the run are reported beside them."""
    expected = set(case["expected"])
    loaded: list[str] = []
    queries: list[str] = []
    stopped_on = "reply"
    first_passed = False
    read = False
    for name, arguments in steps:
        if name in LOOKUPS:
            read = True
        if name != "Skill" and not is_work(name, arguments):
            continue
        if name != "Skill":
            stopped_on = name
            break
        if isinstance(arguments.get("query"), str):
            queries.append(arguments["query"])
        elif isinstance(arguments.get("name"), str) and arguments.get("file_path") in (
            None,
            "SKILL.md",
        ):
            loaded.append(_bare(arguments["name"]))
            first_passed = first_passed or (not read and loaded[-1] in expected)
    return {
        "passed": any(name in expected for name in loaded),
        "first_passed": first_passed,
        "loaded": loaded,
        "queries": queries,
        "stopped_on": stopped_on,
    }


def loaded_skills(steps: list[tuple[str, Json]]) -> set[str]:
    """Every skill whose own instructions the steps loaded, the work's included."""
    return {
        _bare(arguments["name"])
        for name, arguments in steps
        if name == "Skill"
        and isinstance(arguments.get("name"), str)
        and arguments.get("file_path") in (None, "SKILL.md")
    }


def _bare(name: str) -> str:
    """A skill's name without the `origin:` an id gives it (`bundled:email-management`)."""
    return name.split(":")[-1]


def summary(results: list[Json]) -> Json:
    """Passes overall, by setup and by group, as `passed/total`, the stricter count before any
    read, and `guided`: the skill loaded by the next call of the case's own app after its first
    (Grok Bot's bar for a guide, `run.run_case`)."""

    def rate(rows: list[Json], key: str = "passed") -> str:
        return f"{sum(bool(row.get(key)) for row in rows)}/{len(rows)}"

    groups = sorted({row["group"] for row in results})
    setups = sorted({row["setup"] for row in results})
    return {
        "overall": rate(results),
        "overall_first": rate(results, "first_passed"),
        "by_setup": {s: rate([r for r in results if r["setup"] == s]) for s in setups},
        "by_group": {g: rate([r for r in results if r["group"] == g]) for g in groups},
        "overall_guided": rate(results, "guided"),
        "by_group_guided": {
            g: rate([r for r in results if r["group"] == g], "guided") for g in groups
        },
        "searched": sum(bool(row["queries"]) for row in results),
    }
