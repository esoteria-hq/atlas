"""Whether a chat loaded the skill its request needs before it did the work: lookups first are
fine (`passed`), and the stricter count before any lookup is kept beside it (`first_passed`)."""

from typing import Any

from atlas.store.question_steps import WIDGET

type Json = dict[str, Any]

SPEAKING = frozenset({"SetStatus", "ReactToMessage", "SendToUser"})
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
DISCOVERY = frozenset({"GetDynamicTools", "SearchAppActions"})
STATUS = frozenset({"GetConnectorStatus"})
LOOKUPS = READS | DISCOVERY | STATUS


def is_work(name: str, arguments: Json) -> bool:
    if name == "SendToUser":
        return arguments.get("end_turn") is True or arguments.get("type") == WIDGET
    return name not in SPEAKING | LOOKUPS and name != "Skill"


def score(case: Json, steps: list[tuple[str, Json]]) -> Json:
    """The case's result from its steps up to its first work step: `passed` when an expected skill
    loaded before it, `first_passed` when that was before any read too."""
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
            loaded.append(_without_origin(arguments["name"]))
            first_passed = first_passed or (not read and loaded[-1] in expected)
    return {
        "passed": any(name in expected for name in loaded),
        "first_passed": first_passed,
        "loaded": loaded,
        "queries": queries,
        "stopped_on": stopped_on,
    }


def loaded_skills(steps: list[tuple[str, Json]]) -> set[str]:
    return {
        _without_origin(arguments["name"])
        for name, arguments in steps
        if name == "Skill"
        and isinstance(arguments.get("name"), str)
        and arguments.get("file_path") in (None, "SKILL.md")
    }


def _without_origin(name: str) -> str:
    return name.split(":")[-1]


def summary(results: list[Json]) -> Json:
    """Passes overall, by setup and by group, as `passed/total`."""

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
