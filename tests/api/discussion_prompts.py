"""Read the prompt a real execution.ask discussion sends to the model."""

from tests.api.atlas_card_results import settled
from tests.api.rpc import Rpc
from tests.api.task_waits import wait_for
from tests.api.test_atlas_card_contract import routine_run
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent


def discussion_prompt(fake_openai: FakeOpenAI, rpc: Rpc) -> str:
    """Finish a routine's run, ask about it, and return that discussion's system prompt."""
    fake_openai.reply("Nothing new.")
    task_id = routine_run(rpc)
    assert settled(rpc, task_id)["task"]["status"] == "completed"
    before = len(fake_openai.requests)
    fake_openai.reply("Here is what I checked.")
    asked = rpc.call("execution.ask", {"task_id": task_id, "text": "What did you check?"})
    wait_for(rpc, asked["task_id"], "completed")
    return prompt_sent(fake_openai.requests[before])
