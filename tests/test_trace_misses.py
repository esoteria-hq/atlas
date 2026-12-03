import json
import time
import uuid
from contextlib import closing
from pathlib import Path

from atlas import paths
from atlas.store import observations, open_items
from atlas.store.db import connect, transaction
from evals.noise.gate import load
from tests.store import cards_log_records as cards_records
from tests.trace_command_cases import atlas, refused

HOUR = cards_records.HOUR
ASKED = "Can you send the Q4 numbers for the board pack by Thursday? The board meets Friday."


def asleep_email(thread: str, *, at: float, scores: dict[str, float]) -> str:
    """An email on `thread` with its words and a list's marks, left asleep by the Decision model
    with `scores`, as `ambient_decision` keeps its verdict; its row."""
    version = uuid.uuid4().hex
    context: dict[str, object] = {
        "message": {
            "thread_id": thread,
            "subject": "Board pack",
            "sender": {"address": "ana@acme.com", "name": "Ana Cruz"},
            "list_id": "<board.acme.com>",
        },
        "current_thread": {
            "messages": [
                {
                    "message_id": version,
                    "sender": "Ana Cruz <ana@acme.com>",
                    "to": "Rowan <rowan@acme.com>",
                    "date": "Mon, 16 Nov 2026 09:00:00 +0000",
                    "subject": "Board pack",
                    "text": ASKED,
                }
            ]
        },
        "from_user": False,
    }
    with closing(connect()) as database:
        change = observations.Observation(
            "mail.changed", "acme-mail", version, version, at, context
        )
        row = observations.receive(database, change, at).id
        with transaction(database):
            database.execute(
                "INSERT INTO ambient_decisions(observation_id,decided_at,woke,scores_json,item_id,"
                "model) VALUES(?,?,0,?,NULL,'jev-1')",
                (row, at, json.dumps(scores)),
            )
        observations.cancel(database, change, why="The Decision model found nothing to wake for")
    return row


def an_item(goal: str, text: str, *, at: float) -> str:
    with closing(connect()) as database, transaction(database):
        return open_items.add(
            database,
            {
                "goal_key": goal,
                "text": text,
                "done_when": "Ana has the board pack.",
                "next": "Wait for Ana.",
                "waiting_on": "them",
                "people": ["Ana Cruz"],
            },
            evidence="Ana asked.",
            task_id="",
            now=at,
        ).id


def users_rules() -> None:
    memories = paths.memories_dir()
    memories.mkdir(parents=True, exist_ok=True)
    paths.memory_file().write_text(
        "# Memory\n\n## Preferences\n- Never bring me newsletters.\n\n## Facts\n- Sells pilots.\n"
    )
    paths.heartbeat_file().write_text("- Tell me when a board member writes.\n")


def test_a_change_left_asleep_that_the_user_handled_becomes_a_case_the_gate_loads(
    isolated_home: Path, tmp_path: Path
) -> None:
    at = time.time() - 6 * HOUR
    before = an_item("board-pack", "Board pack: send Ana the Q4 numbers", at=at - HOUR)
    an_item("later", "Something opened after the change", at=at + HOUR)
    users_rules()
    row = asleep_email("board-pack", at=at, scores={"ask_or_promise": 0.41, "automated": 0.82})
    cards_records.users_reply("board-pack", at + 2 * HOUR - 60)
    out = tmp_path / "misses.json"

    printed = atlas(isolated_home, "trace", "misses", "--days", "28", "--out", str(out))

    corpus = load(out)
    [case] = corpus["cases"]
    assert case["id"] == f"miss-{row[:8]}"
    assert (case["kind"], case["expect"]) == ("mail", "wake")
    assert case["why"] == "The user handled it themselves within 2 hours."
    assert case["thread"] == [
        {
            "sender": "Ana Cruz <ana@acme.com>",
            "to": "Rowan <rowan@acme.com>",
            "subject": "Board pack",
            "text": ASKED,
        }
    ]
    assert case["headers"] == {"list_id": "<board.acme.com>"}
    assert case["items"] == [before]
    assert corpus["items"][before] == {
        "text": "Board pack: send Ana the Q4 numbers",
        "done_when": "Ana has the board pack.",
        "people": ["Ana Cruz"],
    }
    assert case["rules"] == ["Never bring me newsletters."]
    assert case["checks"] == ["Tell me when a board member writes."]
    assert case["then"]["scores"] == {"ask_or_promise": 0.41, "automated": 0.82}
    assert case["then"]["missing"] == []
    assert str(out) in printed
    assert "scrub" in printed
    assert f"miss-{row[:8]}" in printed


def test_a_miss_two_days_old_still_has_the_emails_words(
    isolated_home: Path, tmp_path: Path
) -> None:
    at = time.time() - 2 * cards_records.DAY
    asleep_email("board-pack", at=at, scores={"automated": 0.9})
    cards_records.users_reply("board-pack", at + 30 * HOUR)
    with closing(connect()) as database:
        observations.forget_context(database, time.time())
    out = tmp_path / "misses.json"

    atlas(isolated_home, "trace", "misses", "--out", str(out))

    [case] = load(out)["cases"]
    assert [message["text"] for message in case["thread"]] == [ASKED]
    assert case["headers"] == {"list_id": "<board.acme.com>"}
    assert case["then"]["missing"] == []


def test_a_case_whose_words_thinned_after_three_days_says_what_is_missing(
    isolated_home: Path, tmp_path: Path
) -> None:
    at = time.time() - 4 * cards_records.DAY
    asleep_email("board-pack", at=at, scores={"automated": 0.9})
    cards_records.users_reply("board-pack", at + 30 * HOUR)
    with closing(connect()) as database:
        observations.forget_context(database, time.time())
    out = tmp_path / "misses.json"

    printed = atlas(isolated_home, "trace", "misses", "--out", str(out))

    [case] = load(out)["cases"]
    assert case["thread"] == [{"sender": "ana@acme.com", "subject": "Board pack", "text": ""}]
    assert case["why"] == "The user handled it themselves within 30 hours."
    missing = case["then"]["missing"]
    assert any("words" in each for each in missing)
    assert any("List-Id" in each for each in missing)
    assert "words" in printed


def test_a_wake_up_that_brought_nothing_is_for_review_not_a_gate_case(
    isolated_home: Path, tmp_path: Path
) -> None:
    at = time.time() - 6 * HOUR
    work = cards_records.wake_up("renewal", at=at)
    cards_records.ended(work, at=at + 60)
    cards_records.users_reply("renewal", at + HOUR)
    out = tmp_path / "misses.json"

    printed = atlas(isolated_home, "trace", "misses", "--out", str(out))

    written = json.loads(out.read_text())
    assert load(out)["cases"] == []
    [review] = written["review"]
    assert (review["work"], review["thread"]) == (work, "renewal")
    assert "Atlas's judgment" in printed
    assert "the user handled it within 1 hour." in printed


def test_no_miss_writes_no_file(isolated_home: Path, tmp_path: Path) -> None:
    cards_records.asleep("quiet", at=time.time() - HOUR)
    out = tmp_path / "misses.json"

    printed = atlas(isolated_home, "trace", "misses", "--out", str(out))

    assert "No misses in the last 28 days." in printed
    assert not out.exists()


def test_it_refuses_to_write_into_the_evals_folder(isolated_home: Path) -> None:
    gate = Path(__file__).resolve().parents[1] / "evals" / "noise" / "misses.json"

    code, said = refused(isolated_home, "trace", "misses", "--out", str(gate))

    assert code != 0
    assert "outside the repo" in said
    assert not gate.exists()
