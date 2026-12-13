"""RLMExecute tool: runs Python cells inside the session's sandboxed persistent RLM REPL."""

from pydantic import BaseModel, Field

from atlas.config import token_trials
from atlas.config_rlm import RLM_TRIAL
from atlas.tools.registry import (
    RLM_EXECUTE,
    Effects,
    JsonObject,
    Step,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
    typed_handler,
)


class RlmExecuteParams(BaseModel):
    code: str = Field(
        min_length=1,
        description=(
            "Python code to execute in the persistent sandboxed RLM REPL. Variables persist across "
            "calls. Available: `ctx`, `contexts`, `tool_outputs`, `_out_N`, `variables()`, "
            "`session_messages()`, `memory_read()`, `rolodex_index()`, `rolodex_search()`, "
            "`atlas_tool(name, **kwargs)`, `llm_query(...)`, `llm_batch(...)`, `rlm_query(...)`, "
            "and `set_answer(value)`."
        ),
    )
    description: str = Field(
        default="",
        max_length=160,
        description="Short plain-language description of what this step inspects or computes.",
    )


SCHEMA: JsonObject = schema_from_model(
    "Run Python code in the session's persistent sandboxed RLM REPL to inspect offloaded context "
    "(`ctx`) or tool outputs (`_out_N`), call Atlas tools programmatically (`atlas_tool`), or fan "
    "out parallel/recursive sub-LM calls (`llm_batch`, `llm_query`, `rlm_query`). Only stdout "
    "summaries return to your context window; large data stays in REPL variables.",
    RlmExecuteParams,
)


async def _run_rlm_execute(params: RlmExecuteParams, context: ToolContext) -> str:
    executor = context.decision.rlm_execute
    if executor is None:
        return tool_error(
            "RLM execution is not active in this run. Enable token_trials.rlm_engine."
        )
    return await executor(params.code, params.description, context)


register(
    RLM_EXECUTE,
    SCHEMA,
    typed_handler(RlmExecuteParams, _run_rlm_execute),
    namespace="atlas",
    needs=None,
    effects=Effects(),
    step=Step(words=("run", "Python context inspection")),
    check_fn=lambda: RLM_TRIAL in token_trials(),
)
