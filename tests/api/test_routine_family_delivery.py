"""Delegated outputs share the owning card's delivery decision."""

from tests.api.rpc import Json, Rpc
from tests.api.task_waits import wait_for
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.waits import until


def test_child_publication_surfaces_an_empty_parent_answer(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
) -> None:
    def child(body: Json) -> bool:
        return prompt_sent(body).startswith("You are Atlas running as the knowledgeWork Subagent.")

    def root(body: Json) -> bool:
        return "\n## Routine run\n" in prompt_sent(body)

    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "knowledgeWork",
                "description": "Subagent",
                "prompt": "Create quote.pdf",
            },
        ),
        when=root,
    )
    fake_openai.reply("", when=root)
    fake_openai.reply("", when=root)
    fake_openai.reply(
        ToolCall(
            "WriteDocument",
            {
                "name": "quote.pdf",
                "title": "Quote",
                "blocks": [{"text": "Agreed price: 42000"}],
            },
        ),
        when=child,
    )
    fake_openai.reply("", when=child)
    routine = rpc.call(
        "routine.save",
        {
            "name": "Quote",
            "instruction": "Create a quote PDF through a child",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    # A Subagent's batch wakes the routine once more before it completes.
    wait_for(rpc, task_id, "completed")
    retained = rpc.call("execution.get", {"task_id": task_id})["card"]
    assert retained["files"], rpc.call("task.list", {"task_id": task_id})["tasks"]
    [card] = until(lambda: rpc.call("execution.list")["cards"])
    assert card["id"] == task_id
    assert card["files"][0]["name"] == "quote.pdf"
