"""Read the switched-off-computer fixture's evidence (`fixture evidence`): each engine call it
timed, with the cloud computer contacts started inside it and the seconds they waited.

    python3 .claude/skills/verify-atlas/switched-off-summary.py <evidence.json>
    python3 .claude/skills/verify-atlas/switched-off-summary.py --ended <what> <evidence.json>
    python3 .claude/skills/verify-atlas/switched-off-summary.py --after <what> <evidence.json>

    python3 .claude/skills/verify-atlas/switched-off-summary.py --drain <evidence.json>

With `--ended`, it prints the latest `<what>` call (`session.delete`, `forget everything`) and
exits 0 once that call has ended, 1 while it runs or before it starts. With `--after`, the
contacts made after the latest `<what>` ended. With `--drain`, after `fixture wake`: how the
engine's own upkeep sent the Stops and cleanups still owed (how many, over how long, how many at
once, its longest pass), and the cleanups each chat's delete sent itself; it exits 0 once neither
is owed.
"""

import json
import sys
from pathlib import Path


def inside(call: dict, contacts: list[dict]) -> list[dict]:
    end = call["started"] + call.get("seconds", float("inf"))
    return [each for each in contacts if call["started"] <= each["started"] < end]


def line(call: dict, contacts: list[dict]) -> str:
    made = inside(call, contacts)
    waited = sum(each.get("seconds", 0) for each in made)
    paths = {}
    for each in made:
        paths[each["path"]] = paths.get(each["path"], 0) + 1
    took = f"{call['seconds']:.1f} s" if "seconds" in call else "still running"
    return (
        f"ENGINE {call['what']}: {took}; {len(made)} cloud computer contacts {paths} "
        f"waiting {waited:.1f} s"
    )


def drain(evidence: dict) -> int:
    woke = evidence["woke"]["at"]
    upkeep = [
        each for each in evidence["contacts"] if each["started"] >= woke and not each["caller"]
    ]
    passes = [
        each
        for each in evidence["engine_calls"]
        if each["what"] == "upkeep pass" and each["started"] >= woke and "seconds" in each
    ]
    owed = len(evidence["task_cleanup"]) + evidence["task_revocations"]
    if upkeep:
        end = max(each["started"] + each.get("seconds", 0) for each in upkeep)
        took = end - woke
        stops = sum(each["path"] == "/tasks/stop" for each in upkeep)
        cleanups = sum(each["path"] == "/tasks/delete" for each in upkeep)
        print(
            f"DRAIN the upkeep sent {stops} owed Stops and {cleanups} cleanups, the last answered "
            f"{took:.1f} s after the wake ({len(upkeep) / max(took, 0.001):.1f} a second); each "
            f"answered after {evidence['woke']['answer_after']} s; at most "
            f"{evidence['most_in_flight']} in flight"
        )
    else:
        print("DRAIN the upkeep sent nothing since the wake")
    if passes:
        longest = max(each["seconds"] for each in passes)
        print(f"DRAIN {len(passes)} upkeep passes since the wake, the longest {longest:.1f} s")
    for call in evidence["engine_calls"]:
        if call["what"] == "session.delete" and call["started"] >= woke:
            end = call["started"] + call.get("seconds", 1e9)
            own = [
                each
                for each in evidence["contacts"]
                if each["caller"] == "session.delete" and call["started"] <= each["started"] < end
            ]
            print(
                f"DELETE a chat's delete after the wake took {call.get('seconds', 0):.1f} s and "
                f"sent {len(own)} cleanups itself"
            )
    print(
        f"DRAIN {len(evidence['task_cleanup'])} cleanups and {evidence['task_revocations']} "
        "Stops owed now"
    )
    return 0 if owed == 0 else 1


def main() -> int:
    arguments = sys.argv[1:]
    if arguments[0] == "--drain":
        return drain(json.loads(Path(arguments[1]).read_text()))
    what = after = None
    if arguments[0] == "--ended":
        what, arguments = arguments[1], arguments[2:]
    elif arguments[0] == "--after":
        after, arguments = arguments[1], arguments[2:]
    evidence = json.loads(Path(arguments[0]).read_text())
    calls, contacts = evidence["engine_calls"], evidence["contacts"]
    if after is not None:
        call = [each for each in calls if each["what"] == after][-1]
        end = call["started"] + call["seconds"]
        made = [each for each in contacts if each["started"] >= end]
        last = max([each["started"] for each in contacts] + [end])
        print(
            f"ENGINE after {after} ended: {len(made)} cloud computer contacts in the next "
            f"{last - end:.0f} s (to the last one), waiting "
            f"{sum(each.get('seconds', 0) for each in made):.1f} s; "
            f"{len(evidence['task_cleanup'])} cleanups owed"
        )
        return 0
    if what is not None:
        mine = [each for each in calls if each["what"] == what]
        if not mine or "seconds" not in mine[-1]:
            return 1
        print(line(mine[-1], contacts))
        if what == "forget everything":
            chats = [each for each in calls if each["what"] == "forget everything: one chat"]
            each_took = sorted(each.get("seconds", 0) for each in chats)
            if each_took:
                print(
                    f"ENGINE forget everything took {len(chats)} chats, each {each_took[0]:.1f} to "
                    f"{each_took[-1]:.1f} s (median {each_took[len(each_took) // 2]:.1f} s)"
                )
        print(
            f"ENGINE now: {evidence['sessions']} chats, {evidence['tasks']} tasks, "
            f"{len(evidence['task_cleanup'])} cleanups owed; "
            f"{evidence['machine_contacts']} contacts so far; "
            f"broker asked {evidence['broker_asks']}"
        )
        return 0
    for call in calls:
        if call["what"] != "forget everything: one chat":
            print(line(call, contacts))
    print(
        f"{evidence['machine_contacts']} contacts in all {evidence['machine_contacts_by_path']}, "
        f"waiting {evidence['machine_seconds']} s; broker asked {evidence['broker_asks']}; "
        f"missing wrappers {evidence['engine_calls_missing']}"
    )
    return 0


sys.exit(main())
