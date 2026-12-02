"""FillBrowserForm, Grok Bot's computerUse tool: many fields of the page in front in one call.
Each field is the step it would be on its own (`TypeIntoElement`, `SelectOption`, `ClickElement`
with `checked`), dispatched through the same gate, so its live evidence, scope check, Auto Review
and card are the ones that step has; filling stops at the first field that doesn't go
(.scratch/browser-run-code/issues/01-fill-form.md). A credential field stays Secure Form's and the
Vault's: `TypeIntoElement` refuses it."""

import json
from dataclasses import replace
from typing import cast

from atlas.integrations.cloud_computer_config import browser_configured
from atlas.tools.registry import InARun, JsonObject, ToolContext, dispatch, register, tool_error

_FIELD_TYPES = ("textbox", "checkbox", "radio", "combobox")

SCHEMA: JsonObject = {
    "description": "Fill multiple form fields of the page in front in one call: each field is "
    "typed, picked or set as TypeIntoElement, SelectOption or ClickElement(checked) would, in "
    "order, stopping at the first that doesn't go. Returns which fields were filled and the page "
    "as it stands afterwards. Not for sign-in or payment fields (FillVaultLogin or the Secure "
    "Form), nor for a value with a line break, which would press Enter (TypeIntoElement).",
    "parameters": {
        "type": "object",
        "properties": {
            "fields": {
                "type": "array",
                "minItems": 1,
                "maxItems": 30,
                "description": "Fields to fill in",
                "items": {
                    "type": "object",
                    "properties": {
                        "target": {
                            "type": "integer",
                            "description": "The field's number from the page, the N in [N].",
                        },
                        "name": {"type": "string", "description": "Human-readable field name"},
                        "type": {
                            "type": "string",
                            "enum": list(_FIELD_TYPES),
                            "description": "Type of the field",
                        },
                        "value": {
                            "type": "string",
                            "description": "Value to fill in the field. If the field is a "
                            "checkbox, the value should be `true` or `false`. If the field is a "
                            "combobox, the value should be the text of the option.",
                        },
                    },
                    "required": ["target", "name", "type", "value"],
                },
            }
        },
        "required": ["fields"],
    },
}


def _step(field: JsonObject) -> tuple[str, JsonObject] | str:
    """The step tool and arguments that fill `field` on its own, or why it can't be filled here."""
    ref, kind, value = field.get("target"), field.get("type"), field.get("value")
    if isinstance(ref, bool) or not isinstance(ref, int) or not isinstance(value, str):
        return "Each field needs its number from the page as target and a value."
    match kind:
        case "textbox":
            if "\n" in value or "\r" in value:
                return (
                    "A value with a line break would press Enter: type that field with "
                    "TypeIntoElement instead."
                )
            return "TypeIntoElement", {"ref": ref, "text": value}
        case "combobox":
            return "SelectOption", {"ref": ref, "option": value}
        case "checkbox" | "radio":
            if value not in ("true", "false"):
                return "A checkbox or radio's value is true or false."
            if kind == "radio" and value == "false":
                return "A radio is set by choosing another: give the one to choose, true."
            return "ClickElement", {"ref": ref, "checked": value == "true"}
        case _:
            return f"A field's type is one of {', '.join(_FIELD_TYPES)}."


async def browser_fill_form(args: JsonObject, context: ToolContext) -> str:
    raw = args.get("fields")
    listed = cast(list[object], raw) if isinstance(raw, list) else []
    if not 1 <= len(listed) <= 30:
        return tool_error("Give fields: one to thirty fields to fill, in order.")
    fields = [cast(JsonObject, field) for field in listed if isinstance(field, dict)]
    if len(fields) != len(listed):
        return tool_error("Each field is an object with target, name, type and value.")
    planned: list[tuple[str, JsonObject]] = []
    for field in fields:
        step = _step(field)
        if isinstance(step, str):
            return tool_error(step)
        planned.append(step)
    filled: list[str] = []
    page: JsonObject = {}
    for index, (field, (name, arguments)) in enumerate(zip(fields, planned, strict=True)):
        label = str(field.get("name") or f"[{field['target']}]")
        nested = replace(context, tool_call_id=f"{context.tool_call_id}-field-{index + 1}")
        outcome = await dispatch(name, json.dumps(arguments), nested, offered=context.offered)
        answer = cast(JsonObject, json.loads(outcome.output))
        if not outcome.ok or "approval_id" in answer:
            said = answer.get("error") or answer.get("message") or "It didn't go."
            return json.dumps(
                {"error": str(said), "filled": filled, "stopped_at": label}, ensure_ascii=False
            )
        filled.append(label)
        page = answer
    return json.dumps(
        {**page, "filled": filled, "message": f"Filled {len(filled)} fields."}, ensure_ascii=False
    )


register(
    "FillBrowserForm",
    SCHEMA,
    browser_fill_form,
    check_fn=browser_configured,
    device="cloud computer",
    namespace="cloud-computer",
    step=("fill", "a form on a page"),
    in_a_run=InARun(progress=True),
    screen="page input",
)
