"""What a stop leaves alone: a helper waiting on the user's Hand back and the work above it, which
keeps waiting on it to report (`tasks.stop`). A hand-over ends only on the user's press, as Grok
Bot's ends only on its "button", "viewer-closed" or "dismissed"
(~/code/grok-re/updates-2026-11-13/server/work/host-656edf6/src__shared__box__forever-box.ts:2)."""

from atlas.store import waits
from atlas.store.lifecycles import TASKS

# A task of a stopped tree, as `tasks.stop` reads it: its id, parent, status and wait.
type Row = tuple[str, str | None, str, str | None]


def holding(task_id: str, tree: list[Row]) -> set[str]:
    """Of `task_id`'s `tree`, the helpers below it waiting on the user's Hand back and every task
    between them and it, `task_id` included; none when `task_id` itself is the helper."""
    parents = {row[0]: row[1] for row in tree}
    kept: set[str] = set()
    for each, _, status, wait in tree:
        if each == task_id or not waits.on_hand_back(status, wait):
            continue
        current: str | None = each
        while current is not None and current not in kept:
            kept.add(current)
            current = parents.get(current) if current != task_id else None
    return kept


def ended_under(tree: list[Row], kept: set[str]) -> list[str]:
    """The helpers of `tree` a stop ends right under a task it `kept`: that task waits on its
    hand-over alone, so none of them gives it a report to wake for (`subagent_reports`)."""
    return [
        each
        for each, parent, status, _ in tree
        if parent in kept and each not in kept and status in TASKS.group("unfinished")
    ]
