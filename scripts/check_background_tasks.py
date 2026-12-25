"""Every task the engine starts and nobody awaits has one owner (`BackgroundLoops.start`,
`OneOffTasks.spawn`); this fails a call in `atlas/` that starts a task any other way unless
`EXCEPTIONS` lists its function (docs/adr/2026-11-09-engine-services-declare-what-they-need.md)."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = "atlas"
STARTS = {"create_task", "ensure_future", "run_coroutine_threadsafe", "TaskGroup"}

OWNERS = {
    "atlas/api/background_loops.py": "the loops' supervisor",
    "atlas/one_off_tasks.py": "the one-off tasks' owner",
}

_AWAITED = "awaited by the code that starts it, so stopping that code stops it"
_SOCKET = "a pump of one socket, ended with it"

# Each function that starts tasks itself, by file and qualified name, with how many it starts and
# why they need no owner.
EXCEPTIONS: dict[tuple[str, str], tuple[int, str]] = {
    # Races and fan-outs the caller awaits before it returns.
    ("atlas/tools/on_the_mac.py", "_wait"): (2, _AWAITED),
    ("atlas/tools/cloud_computer_asks.py", "or_stop"): (2, _AWAITED),
    ("atlas/tools/cloud_computer.py", "park_for_review"): (1, _AWAITED),
    ("atlas/connections/reach.py", "Reach._wait_or_stop"): (2, _AWAITED),
    ("atlas/harness/tool_call.py", "run_call"): (1, _AWAITED),
    ("atlas/harness/tool_call.py", "_Waits.changed_or"): (1, _AWAITED),
    ("atlas/harness/tool_batches.py", "together"): (1, _AWAITED),
    # docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md
    ("atlas/harness/codex_app_server.py", "Connection.next_within"): (1, _AWAITED),
    # docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md
    ("atlas/harness/subscription_parallel.py", "ParallelWave.start"): (1, _AWAITED),
    # docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md
    ("atlas/harness/subscription_parallel.py", "poll_wave_and_queue"): (2, _AWAITED),
    ("atlas/harness/claude_turns.py", "_Turn.events"): (1, _AWAITED),
    # Early background compaction for one active run, cancelled and awaited on run exit
    # (docs/adr/2026-10-09-compression-rewrites-a-session-in-place.md).
    ("atlas/harness/async_compaction.py", "AsyncCompactor.maybe_start"): (
        1,
        "a run's early summary, cancelled and awaited by AsyncCompactor.aclose when the run ends",
    ),
    ("atlas/devices/devices.py", "_within"): (2, _AWAITED),
    ("atlas/proactive/worker.py", "Worker._run_held"): (2, _AWAITED),
    # Each cadence's page looks, a task group the page-change Loop concern awaits.
    ("atlas/api/page_changes.py", "PageChanges.follow"): (2, _AWAITED),
    # Awaited, shielded, by every run that needs it; Forget everything stops the runs.
    ("atlas/tools/moving_in.py", "move_in_once"): (
        1,
        "a move into the cloud computer the runs share",
    ),
    # The pass that starts it hands it over (`part_of_pass`), so it stops with its loop.
    ("atlas/api/task_recovery.py", "_take_up"): (1, "part of its loop's pass"),
    # The lanes owed Stops and cleanups go out in, a task group the upkeep pass awaits.
    ("atlas/api/task_cleanup.py", "_send_each"): (2, _AWAITED),
    ("atlas/api/financial.py", "recover"): (1, "the loop's own, cancelled when its run ends"),
    # One connection's pumps.
    ("atlas/api/ws.py", "websocket_router.<locals>.websocket"): (1, _SOCKET),
    # docs/adr/2026-12-07-ending-the-engines-token-closes-the-sockets-it-opened.md
    ("atlas/api/auth.py", "OpenSockets.carry"): (1, "the close a socket gets when its token ends"),
    ("atlas/api/screen_ws.py", "_pump"): (2, _SOCKET),
    # docs/adr/2026-12-07-atlas-hears-the-user-on-their-own-computer-by-default.md
    ("atlas/api/voice_ws.py", "_race"): (2, _AWAITED),
    ("atlas/api/mac_route_ws.py", "MacRouteRelay.carry"): (4, _SOCKET),
    ("atlas/voice/deepgram_stt.py", "DeepgramStream.__init__"): (
        1,
        "the reader of one speech stream",
    ),
    # docs/adr/2026-12-07-settings-speech-chooses-how-atlas-hears-the-user.md
    ("atlas/voice/local_realtime.py", "LocalRealtimeStream.__init__"): (
        1,
        "the reader of one local realtime speech stream",
    ),
    # docs/adr/2026-12-13-atlas-speaks-voice-memos-locally-by-default.md
    ("atlas/voice/call_session.py", "VoiceCallSession._schedule_turn"): (
        1,
        "one live voice call's active assistant turn, cancelled on barge-in or close",
    ),
    # docs/adr/2026-12-13-atlas-speaks-voice-memos-locally-by-default.md
    ("atlas/voice/call_session.py", "VoiceCallSession._stream_one_round"): (
        1,
        _AWAITED,
    ),
    # A take heard while it is spoken, on this computer or by the cloud service the user chose
    # (docs/adr/2026-12-07-settings-speech-chooses-how-atlas-hears-the-user.md).
    ("atlas/voice/whole_takes.py", "WholeTakeStream.__init__"): (
        1,
        "the listener of one speech stream, ended with it",
    ),
    # A local speech model's download, one at a time per model, which Settings › Speech's Cancel
    # and Delete stop (`LocalModels.cancel`) and the engine's model loop awaits
    # (docs/adr/2026-12-07-settings-speech-chooses-how-atlas-hears-the-user.md).
    ("atlas/local_models.py", "LocalModels.start"): (1, "a speech model's download"),
    # A local embedding model's download, one at a time per model, which Settings › Models ›
    # Embeddings' Cancel and Delete stop (`LocalEmbeddingDownloads.cancel`)
    # (docs/adr/2026-12-09-settings-embeddings-selects-how-atlas-matches-skills.md).
    ("atlas/local_embeddings.py", "LocalEmbeddingDownloads.start"): (
        1,
        "an embedding model's download",
    ),
    # A local voice-memo TTS model's download, one at a time per model, which Settings › Models ›
    # Audio's Cancel and Delete stop (`LocalTtsDownloads.cancel`)
    # (docs/adr/2026-12-13-atlas-speaks-voice-memos-locally-by-default.md).
    ("atlas/local_tts.py", "LocalTtsDownloads.start"): (
        1,
        "a local TTS model's download",
    ),
    # A keyed request's own work, awaited (shielded) by the request and any repeat of its key.
    ("atlas/api/request_keys.py", "RequestsGoing.start"): (1, "a keyed request's work"),
    # A chat's run forwarded to its clients; the session that holds it stops it.
    ("atlas/api/live_sessions.py", "LiveSession.start_run"): (1, "the run its session forwards"),
    # Owned by a client the engine closes (`own_work`'s `cloud_computer`); reads no user data.
    ("atlas/integrations/cloud_computer_wake.py", "MachineWake.wake_soon"): (1, "a broker wake"),
    ("atlas/integrations/cloud_computer_wake.py", "MachineWake._early"): (
        1,
        "the start an early wake set off, followed to ready",
    ),
    ("atlas/integrations/cloud_computer_screen.py", "HolderReads.ask"): (
        1,
        "a read of who holds a Screen, cancelled by its client's aclose",
    ),
    ("atlas/tools/cloud_computer.py", "_let_go_if_parked"): (1, "a parked page let go after Stop"),
    # Started from a worker thread; Forget everything stops it itself (`YourVoice.aclose`).
    ("atlas/your_voice/learn.py", "YourVoice._start"): (1, "Your voice's learning"),
    # The machine broker's socket: a request's answer and the read that hears its asker hang up.
    ("atlas/machines/socket.py", "serve_broker.<locals>.serve"): (1, _AWAITED),
    ("atlas/machines/socket.py", "_answered_first"): (1, _AWAITED),
    # The gateway runs as its own process, with no Forget everything
    # (docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md).
    ("atlas/gateway/billing.py", "ShownPrice.__call__"): (1, "the gateway's process"),
    # WebSocket relay pumps for the standalone gateway process
    # (docs/adr/2026-10-17-the-gateway-checks-plans-and-a-builder-makes-profiles.md).
    ("atlas/gateway/socket_relay.py", "_pump"): (3, "the gateway's process"),
}

FIX = (
    "start it through its owner: a long-lived loop with `BackgroundLoops.start` (or a `Loop` "
    "concern in `api/own_work.py`), a one-off task with `OneOffTasks.spawn(kind, work)`, a new "
    "kind added to `one_off_tasks.OneOffKind`; or, when it needs no owner, add its function to "
    "`EXCEPTIONS` in scripts/check_background_tasks.py with its count and why"
)


def starts(source: str) -> list[tuple[int, str, str]]:
    """Each place in `source` that starts a task: its line, the enclosing function's qualified
    name (`<module>` outside one) and what it calls; or that imports one of those under another
    name (`create_task as begin`)."""
    # Parsing a module that never says one of the names was nearly all of this check's time.
    if not any(name in source for name in STARTS):
        return []
    found: list[tuple[int, str, str]] = []

    def walk(node: ast.AST, scope: str, in_class: bool) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                # Python's own qualified names: `f.<locals>.g`, `C.method`.
                joint = "." if in_class else ".<locals>."
                named = child.name if scope == "<module>" else f"{scope}{joint}{child.name}"
                walk(child, named, isinstance(child, ast.ClassDef))
                continue
            if isinstance(child, ast.Attribute | ast.Name) and (name := _started(child)):
                found.append((child.lineno, scope, name))
            if isinstance(child, ast.ImportFrom):
                found.extend(
                    (child.lineno, scope, f"{alias.name} as {alias.asname}")
                    for alias in child.names
                    if alias.name in STARTS and alias.asname not in (None, alias.name)
                )
            walk(child, scope, in_class)

    walk(ast.parse(source), "<module>", False)
    return found


def _started(node: ast.Attribute | ast.Name) -> str | None:
    name = node.attr if isinstance(node, ast.Attribute) else node.id
    return name if name in STARTS else None


def problems(root: Path = ROOT) -> list[str]:
    found: list[str] = []
    excused: dict[tuple[str, str], list[int]] = {}
    for path in sorted((root / ENGINE).rglob("*.py")):
        relative = path.relative_to(root).as_posix()
        if relative in OWNERS:
            continue
        for line, scope, name in starts(path.read_text()):
            if " as " in name:
                found.append(
                    f"{relative}:{line}: {scope} imports {name}: import it by its own name, so "
                    "each task it starts is checked"
                )
            elif (relative, scope) in EXCEPTIONS:
                excused.setdefault((relative, scope), []).append(line)
            else:
                found.append(f"{relative}:{line}: {scope} starts a task with {name}: {FIX}")
    for (relative, scope), (count, why) in sorted(EXCEPTIONS.items()):
        lines = excused.get((relative, scope), [])
        if not lines:
            found.append(
                f"scripts/check_background_tasks.py: EXCEPTIONS lists {relative}'s {scope}, which "
                "no longer starts a task: remove it"
            )
        elif len(lines) > count:
            found.append(
                f"{relative}:{lines[count]}: {scope} starts {len(lines)} tasks, and EXCEPTIONS "
                f"excuses {count} ({why}): {FIX}"
            )
        elif len(lines) < count:
            found.append(
                f"scripts/check_background_tasks.py: EXCEPTIONS excuses {count} tasks in "
                f"{relative}'s {scope}, which now starts {len(lines)}: lower its count"
            )
    return found


def main() -> int:
    found = problems()
    for problem in found:
        print(problem)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
