"""Set a changed Rolodex's score beside the score before the change: two reports run.py wrote, on
the questions both asked. First what got worse and what got better, question by question, then
the sums and each kind of question side by side, then what each reading wrote and cost.

Run from the repo root:
`PYTHONPATH=. uv run python evals/rolodex-score/compare.py <before.json> <after.json>`."""

import argparse
import importlib.util
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

type Json = dict[str, Any]

HERE = Path(__file__).parent
# The sums set side by side, with how each reads and whether more is better.
SUMS = (
    ("correct", "right answers", "{:.0%}", True),
    ("evidence_recall", "evidence opened", "{:.0%}", True),
    ("page_read", "subject's page read", "{:.0%}", True),
    ("tool_calls", "lookups a chat", "{:.1f}", False),
    ("seconds", "seconds a chat", "{:.1f}", False),
    ("input_tokens", "tokens in a chat", "{:,.0f}", False),
    ("cost_usd", "cost of all chats", "${:.4f}", False),
)


def _scoring() -> Any:
    specification = importlib.util.spec_from_file_location(
        "rolodex_score_scoring", HERE / "scoring.py"
    )
    assert specification and specification.loader
    module = importlib.util.module_from_spec(specification)
    sys.modules[specification.name] = module
    specification.loader.exec_module(module)
    return module


def _by_question(report: Json) -> dict[tuple[str, str], list[Json]]:
    tries: dict[tuple[str, str], list[Json]] = defaultdict(list)
    for case in report["cases"]:
        tries[(case["user"], case["id"])].append(case)
    return tries


def _steady(tries: list[Json]) -> bool | None:
    """True when every try was right, False when none was, None when they differ."""
    right = {bool(each["passed"]) for each in tries}
    return right.pop() if len(right) == 1 else None


def compare(before: Json, after: Json) -> Json:
    """What changed between two reports, on the questions both asked."""
    scoring = _scoring()
    old, new = _by_question(before), _by_question(after)
    shared = sorted(old.keys() & new.keys())
    worse: list[Json] = []
    better: list[Json] = []
    unsteady: list[Json] = []
    for key in shared:
        was, now = _steady(old[key]), _steady(new[key])
        row = {
            "user": key[0],
            "id": key[1],
            "kind": new[key][0]["kind"],
            "ask": new[key][0]["ask"],
            "before": [each["passed"] for each in old[key]],
            "after": [each["passed"] for each in new[key]],
            "missing_after": new[key][-1]["missing"],
            "answer_after": new[key][-1]["answer"],
        }
        if was is True and now is False:
            worse.append(row)
        elif was is False and now is True:
            better.append(row)
        elif was != now:
            unsteady.append(row)
    keep = set(shared)
    sums_before = scoring.summary([c for c in before["cases"] if (c["user"], c["id"]) in keep])
    sums_after = scoring.summary([c for c in after["cases"] if (c["user"], c["id"]) in keep])
    return {
        "before": before.get("commit", ""),
        "after": after.get("commit", ""),
        "questions": len(shared),
        "only_before": sorted(f"{u}/{q}" for u, q in old.keys() - new.keys()),
        "only_after": sorted(f"{u}/{q}" for u, q in new.keys() - old.keys()),
        "worse": worse,
        "better": better,
        "unsteady": unsteady,
        "sums": {"before": sums_before, "after": sums_after},
        "fills": _fills(before, after),
        "not_backed": {"before": not_backed(before), "after": not_backed(after)},
    }


def _fills(before: Json, after: Json) -> list[Json]:
    """Each user's reading before and after: pages written by kind, seconds and cost."""
    old: dict[str, Json] = {fill["user"]: fill for fill in before.get("fills", [])}
    new: dict[str, Json] = {fill["user"]: fill for fill in after.get("fills", [])}

    def kinds(fill: Json) -> dict[str, int]:
        counted: dict[str, int] = defaultdict(int)
        for page in fill.get("pages", []):
            counted[str(page).split("/", 1)[0]] += 1
        return dict(sorted(counted.items()))

    return [
        {
            "user": user,
            "pages_before": kinds(old.get(user, {})),
            "pages_after": kinds(new.get(user, {})),
            "cost_before": old.get(user, {}).get("cost_usd"),
            "cost_after": new.get(user, {}).get("cost_usd"),
            "seconds_before": old.get(user, {}).get("seconds"),
            "seconds_after": new.get(user, {}).get("seconds"),
            "done_after": new.get(user, {}).get("done"),
            "reused_after": new.get(user, {}).get("reused"),
            "not_backed_before": old.get(user, {}).get("page_check", {}).get("not_backed"),
            "not_backed_after": new.get(user, {}).get("page_check", {}).get("not_backed"),
        }
        for user in sorted(old.keys() | new.keys())
    ]


def not_backed(report: Json) -> float | None:
    """The share of every judged page line the user's mail doesn't back, over all users."""
    checks = [fill["page_check"] for fill in report.get("fills", []) if "page_check" in fill]
    judged = sum(c["supported"] + c["unsupported"] + c["contradicted"] for c in checks)
    wrong = sum(c["unsupported"] + c["contradicted"] for c in checks)
    return wrong / judged if judged else None


def _side_by_side(name: str, old: Json, new: Json) -> list[str]:
    lines: list[str] = []
    for key, words, shape, more_is_better in SUMS:
        was, now = old[key], new[key]
        if was == now:
            mark = ""
        elif (now > was) == more_is_better:
            mark = "  better"
        else:
            mark = "  worse"
        lines.append(f"  {words}: {shape.format(was)} -> {shape.format(now)}{mark}")
    return [name, *lines]


def _share(value: float | None) -> str:
    return "?" if value is None else f"{value:.0%}"


def lines(comparison: Json) -> str:
    """The comparison as text, the regressions first."""
    out = [
        f"Before {comparison['before'] or '?'}, after {comparison['after'] or '?'}:"
        f" {comparison['questions']} questions both asked.",
        "",
        f"Worse: right every try before, wrong every try now ({len(comparison['worse'])})",
    ]
    for row in comparison["worse"]:
        out.append(f"  {row['user']}/{row['id']} ({row['kind']}): {row['ask']}")
        out.append(f"    missing now: {row['missing_after']}")
    out.append(f"Better: wrong every try before, right every try now ({len(comparison['better'])})")
    out += [f"  {r['user']}/{r['id']} ({r['kind']}): {r['ask']}" for r in comparison["better"]]
    out.append(
        f"Unsteady: tries disagree, so not counted either way ({len(comparison['unsteady'])})"
    )
    out += [
        f"  {r['user']}/{r['id']}: before {r['before']}, after {r['after']}"
        for r in comparison["unsteady"]
    ]
    old, new = comparison["sums"]["before"], comparison["sums"]["after"]
    out += ["", *_side_by_side("Every question", old["all"], new["all"])]
    for kind in sorted(old["by_kind"].keys() & new["by_kind"].keys()):
        out += _side_by_side(f"Kind: {kind}", old["by_kind"][kind], new["by_kind"][kind])[:2]
    was, now = comparison["not_backed"]["before"], comparison["not_backed"]["after"]
    if was is not None or now is not None:
        out.append("")
        out.append(f"Page lines the user's mail doesn't back: {_share(was)} -> {_share(now)}")
    out.append("")
    out.append("What each reading wrote")
    for fill in comparison["fills"]:
        if fill.get("reused_after"):
            out.append(f"  {fill['user']}: asked again on the Rolodex the before's reading wrote")
            continue
        out.append(
            f"  {fill['user']}: {fill['pages_before']} -> {fill['pages_after']},"
            f" ${fill['cost_before']} -> ${fill['cost_after']},"
            f" {fill['seconds_before']}s -> {fill['seconds_after']}s,"
            f" not backed {_share(fill['not_backed_before'])} -> {_share(fill['not_backed_after'])}"
            + ("" if fill["done_after"] in (True, None) else "  (first fill not done)")
        )
    if comparison["only_before"] or comparison["only_after"]:
        out.append("")
        out.append(f"Asked only before: {comparison['only_before']}")
        out.append(f"Asked only after: {comparison['only_after']}")
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    known = parser.parse_args()
    before, after = json.loads(known.before.read_text()), json.loads(known.after.read_text())
    print(lines(compare(before, after)))


if __name__ == "__main__":
    main()
