"""A pre-proactivity profile opens its retained routine cards through the upgraded public API."""

import json
import shutil
from pathlib import Path

from atlas.api.app import create_app
from atlas.store import db
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI


def legacy_profile(folder: Path) -> None:
    """Build an actual earlier schema with a retained report, follow-up, question and answer."""
    folder.mkdir()
    for migration in db.MIGRATIONS.iterdir():
        if (
            migration.suffix == ".sql"
            and migration.name < "202610141300_proactive_card_origins.sql"
        ):
            shutil.copyfile(migration, folder / migration.name)
    shutil.copyfile(db.MIGRATIONS / "batches.json", folder / "batches.json")
    database = db.open_database()
    try:
        db.migrate(database, folder)
        with db.transaction(database):
            for identity in ("legacy-job", "legacy-discussion"):
                database.execute(
                    "INSERT INTO sessions(id,source,model,started_at,last_activity_at) "
                    "VALUES(?,'job','legacy-model',1791558000,1791558000)",
                    (identity,),
                )
            database.execute(
                "INSERT INTO routines(id,name,instruction,timezone,enabled,created_at) "
                "VALUES('legacy-routine','Monday pipeline','Review pipeline','UTC',0,1791558000)"
            )
            for identity, session, result in (
                ("legacy-root", "legacy-job", "Legacy pipeline report."),
                ("legacy-followup", "legacy-discussion", "Legacy discussion answer."),
            ):
                database.execute(
                    "INSERT INTO tasks(id,session_id,message_id,instruction,trigger,toolset,status,"
                    "result,created_at,updated_at) VALUES(?,?,1,'Review pipeline',"
                    "'job','proactive',"
                    "'completed',?,1791558000,1791558000)",
                    (identity, session, result),
                )
            database.execute(
                "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,"
                "discussion_session_id,visible) VALUES('legacy-root','legacy-routine',"
                "'Monday pipeline',1791558000,'legacy-discussion',1)"
            )
            database.execute(
                "INSERT INTO execution_followups VALUES('legacy-followup','legacy-root')"
            )
            database.execute(
                "INSERT INTO routine_progress(task_id,progress_json,quiet) "
                "VALUES('legacy-root','{}',0)"
            )
            database.execute(
                "INSERT INTO execution_answers "
                "VALUES('legacy-root','legacy-question',?,?,1791558000)",
                (
                    json.dumps([{"question": "Which pipeline?", "options": ["Acme", "All"]}]),
                    "Acme",
                ),
            )
    finally:
        database.close()


def test_routine_card_question_answer_and_followup_survive_profile_upgrade(
    isolated_home: Path,
    tmp_path: Path,
    fake_openai: FakeOpenAI,
) -> None:
    legacy_profile(tmp_path / "legacy-migrations")
    application = create_app(openai=fake_openai.client(), learn_your_voice=False, run_briefs=False)
    with rep_client(application) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        card = rpc.call("execution.get", {"task_id": "legacy-root"})["card"]
        assert card["origin"] == {"kind": "routine", "id": "legacy-routine"}
        assert card["title"] == "Monday pipeline"
        assert card["task"]["result"] == "Legacy pipeline report."
        assert card["answers"][0]["answer"] == "Acme"
        assert card["answers"][0]["question_id"] == "legacy-question"
        assert card["followups"][0]["result"] == "Legacy discussion answer."
        assert rpc.call("execution.list")["cards"][0]["id"] == "legacy-root"
        assert rpc.call("session.list")["sessions"] == []
