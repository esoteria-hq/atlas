"""Typed refusals returned by JSON-RPC handlers."""

from collections.abc import Collection

from pydantic import ValidationError

from atlas.api.contracts.rpc import RpcErrorCode, SpokenConfirmationData


class RpcError(Exception):
    """A handler's refusal, exposed with its public code and explanation."""

    def __init__(
        self, code: RpcErrorCode, message: str, data: SpokenConfirmationData | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def invalid_params_message(error: ValidationError, fields: Collection[str] = ()) -> str:
    """Keep actionable guidance without exposing input, nested keys or schema branch names."""
    messages: list[str] = []
    basic = {"missing": "Field required.", "string_type": "Input should be a valid string."}
    for failure in error.errors(include_url=False, include_context=True, include_input=False):
        location = failure["loc"]
        top = location[0] if location and isinstance(location[0], str) else None
        field = top.replace("_", " ") if top is not None and top in fields else None
        retry = f"Check {field} and try again." if field else "Check those fields and try again."
        kind = failure["type"]
        if len(location) > 1:
            message = retry
        elif kind == "extra_forbidden":
            message = "Remove unsupported fields and try again."
        elif kind == "value_error":
            message = failure["msg"].removeprefix("Value error, ")
            if not message.endswith((".", "!", "?")):
                message += "."
        elif field and kind in {"too_long", "too_short"}:
            context = failure.get("ctx") or {}
            limit = context.get("max_length" if kind == "too_long" else "min_length")
            if type(limit) is int and limit >= 0:
                bound = "most" if kind == "too_long" else "least"
                noun = "item" if limit == 1 else "items"
                message = f"{field.capitalize()}: Use at {bound} {limit} {noun}."
            else:
                message = retry
        elif field and kind in basic:
            message = f"{field.capitalize()}: {basic[kind]}"
        else:
            message = retry
        if message not in messages:
            messages.append(message)
    return " ".join(messages) or "Check those fields and try again."
