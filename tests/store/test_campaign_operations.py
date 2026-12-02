"""Campaign operation receipts kept across a tool's rename: work recorded under a tool's old name
(`atlas.tool_names`) is found under its name now, so it is reused and never repeated."""

import hashlib
import json
import sqlite3

from atlas.store import campaign_operations


def _recorded_before_the_rename(database: sqlite3.Connection, identity: str) -> None:
    database.execute(
        "INSERT INTO campaigns VALUES ('cmp_1', 1, 'running', 'task_1', 'session_1', 1.0, 1.0)"
    )
    old_key = hashlib.sha256(json.dumps(["campaign_crm_sync", identity]).encode()).hexdigest()
    database.execute(
        "INSERT INTO campaign_operations(id,campaign_id,input_key,revision,task_id,call_id,tool,"
        "arguments_json,requirements_json,status,result_json,created_at,updated_at) "
        "VALUES ('cop_1','cmp_1',?,1,'task_1','cop_1','campaign_crm_sync','{}','[]',"
        "'completed','{\"recorded\": 1}',1.0,1.0)",
        (old_key,),
    )
    database.commit()


def test_a_receipt_recorded_under_an_old_tool_name_is_found_under_its_name_now(
    database: sqlite3.Connection,
) -> None:
    _recorded_before_the_rename(database, "crm-sync:event-1")

    found = campaign_operations.previous_identity(
        database, "cmp_1", "RecordCampaignInCrm", "crm-sync:event-1"
    )

    assert found is not None
    assert (found["operation_id"], found["status"], found["reused"]) == ("cop_1", "completed", True)
    assert campaign_operations.recorded(database, "cop_1")[0] == "RecordCampaignInCrm"
