"""Submit a retained meeting question and wait for its public task completion event."""

from tests.api.rpc import Json, Rpc


def ask_about_meeting(rpc: Rpc, params: Json) -> Json:
    accepted = rpc.call("meeting.ask", params)
    assert accepted["status"] == "streaming"
    complete = rpc.events_until_complete()[-1]["payload"]
    task = rpc.call("task.list", {"session_id": accepted["session_id"]})["tasks"][-1]
    text = complete.get("text") or f"Task {task['status']}: {task['wait_reason']}."
    return {**accepted, "text": text}
