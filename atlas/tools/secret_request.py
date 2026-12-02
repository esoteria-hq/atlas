"""`RequestSecret`: the Secret request card (GLOSSARY: Secret), Grok Bot's `secret-request`, where
the user pastes an API key or token into a masked box for the cloud computer's commands. Atlas
never sees the value: Submit saves it (`store.cloud_secrets`) and carries the chat on told only
its name, and every later command has it as `$NAME`. Only the user's chat asks: a routine, Atlas's
own work, Compose and Subagents never do (`toolsets`), as Grok Bot's helpers and routine runs
can't send a secret request; they carry on without the key and name it in their result, and the
user's chat asks for it. The run ends once the card shows; the user's Submit or Dismiss is their
answer (`api.secret_requests`)."""

import json
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from atlas.integrations.cloud_computer import cloud_computer_configured
from atlas.store import cloud_secrets, secret_requests
from atlas.tools.registry import (
    InARun,
    JsonObject,
    ToolContext,
    invalid_arguments,
    register,
    tool_error,
)
from atlas.tools.untrusted import carries_a_secret

REQUEST_SECRET = "RequestSecret"


class SecretAsk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[
        str,
        Field(
            min_length=1,
            max_length=128,
            description=(
                "The environment variable commands read it as, in capitals: STRIPE_API_KEY, "
                "APIFY_TOKEN, OPENAI_API_KEY. Use the name the tool or script expects."
            ),
        ),
    ]
    label: Annotated[
        str,
        Field(
            min_length=1,
            max_length=120,
            description="What it is, as the card names it: 'Stripe API key', 'Apify token'.",
        ),
    ]
    description: Annotated[
        str,
        Field(
            max_length=400,
            description=(
                "One sentence on why it's needed and where the user finds it: 'From Stripe's "
                "Developers › API keys, to pull this month's invoices.'"
            ),
        ),
    ] = ""


_DESCRIPTION = (
    "Ask the user for an API key, token or other secret a command on the cloud computer needs, "
    "with a masked card in the chat. The user pastes it there; it is saved for every later "
    "command of every task, which reads it as $NAME, and you never see the value: you are told "
    "only that NAME was saved, or that the user dismissed the card. Use it instead of ever "
    "asking for a key in the chat, and only when the key isn't saved already (echo "
    "$ATLAS_SECRET_NAMES in a command lists the saved names). Never print, copy or send a "
    "secret's value: commands use $NAME. The run ends once the card shows; the user's answer "
    "carries the chat on. Ask too when a Subagent's or a routine's result names a key it was "
    "missing: they can't ask, so the user's chat does. Not for a website's password or code: "
    "use the Secure Form. Returns the request id when the card is ready."
)


async def request_secret(args: JsonObject, context: ToolContext) -> str:
    try:
        asked = SecretAsk.model_validate(args)
    except ValidationError as error:
        return invalid_arguments(error)
    if (why := cloud_secrets.refusal(asked.name)) is not None:
        return tool_error(why)
    if any(carries_a_secret(each) for each in (asked.label, asked.description)):
        return tool_error("Keep values out of the card's words: the user pastes it in the card.")
    request = secret_requests.ask(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        task_id=context.task.id if context.task else None,
        name=asked.name,
        label=asked.label,
        description=asked.description,
        now=context.clock().timestamp(),
    )
    return json.dumps(
        {
            "secret_request": request.id,
            "message": f"Asked the user for {asked.label}; their answer carries this work on.",
        },
        ensure_ascii=False,
    )


register(
    REQUEST_SECRET,
    {"description": _DESCRIPTION, "parameters": SecretAsk.model_json_schema()},
    request_secret,
    check_fn=cloud_computer_configured,
    ends_run=True,
    device="cloud computer",
    namespace="atlas",
    step=("ask", "you for a secret"),
    # A Secret request card: Submit or Dismiss answers it.
    waits_on="answer",
    in_a_run=InARun(honest_waiting=True),
)
