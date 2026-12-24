"""Any Google or Microsoft product for chat: `SearchGoogleMethods` / `SearchMicrosoftMethods` find a
method in that provider's shipped catalogue, with tips for its app; `RunGoogleMethod` /
`RunMicrosoftMethod` call it."""

import json
from typing import Any

import httpx
from pydantic import BaseModel, Field

from atlas.approvals import approvals
from atlas.card_kinds import request_kind
from atlas.connections import files, microsoft
from atlas.connections.reach import (
    NotConnected,
    Reach,
    described,
    held_back,
    named_by,
    not_allowed,
)
from atlas.integrations import (
    api_call,
    api_catalogue,
    microsoft_catalogue,
    microsoft_workbooks,
    provider_catalogues,
)
from atlas.integrations.api_catalogue import BadCall, Method
from atlas.integrations.errors import ProviderError, may_have_done
from atlas.integrations.json_shapes import json_object
from atlas.store.connections import PROVIDER_NAMES
from atlas.store.made_files import remember_made
from atlas.tools.action_decision import levels
from atlas.tools.action_words import REACHES_PEOPLE
from atlas.tools.arguments import count, text
from atlas.tools.call_targets import Found, Target
from atlas.tools.connected import acting, reachable_from
from atlas.tools.drive_follow_ups import edited_at_once, gone_before_call, made_by_atlas
from atlas.tools.proposed_cards import ProposedCard, proposes
from atlas.tools.registry import (
    Account,
    Effects,
    Handler,
    JsonObject,
    Namespace,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)
from atlas.tools.saved import answered
from atlas.tools.skill_guides import usage_guides

_ANSWER_CHARS = 30_000
METHOD_TOOLS: dict[str, tuple[str, str]] = {
    "google": ("SearchGoogleMethods", "RunGoogleMethod"),
    "microsoft": ("SearchMicrosoftMethods", "RunMicrosoftMethod"),
}


class _Refused(Exception):
    """The call can't be made as asked; the message tells the model why."""


def _search_tool(provider: str) -> Handler:
    async def search(args: JsonObject, context: ToolContext) -> str:
        query = text(args, "query")
        if query is None:
            return tool_error("query is required: what the user wants done, in a few words.")
        reaches = _reaches(context, provider)
        found = api_catalogue.search(
            [
                method
                for method in provider_catalogues.methods(provider).values()
                if not reaches or not all(held_back(r.connection, method.product) for r in reaches)
            ],
            query,
            limit=count(args, "max_results", 8, at_most=15),
        )
        runner = METHOD_TOOLS[provider][1]
        message = (
            f"Found {len(found)} methods. Call one with {runner}."
            if runner in context.catalog.offered
            else f"Found {len(found)} methods. {runner} is not available in this run."
        )
        result: JsonObject = {
            "methods": [api_catalogue.described(method) for method in found],
            "usage_guides": usage_guides(context, [provider]),
            "message": message,
        }
        tips = provider_catalogues.notes(provider)
        notes = {method.family: tips[method.family] for method in found if method.family in tips}
        if notes:
            result["notes"] = notes
        return json.dumps(result, ensure_ascii=False)

    return search


def _call_tool(provider: str) -> Handler:
    async def call(args: JsonObject, context: ToolContext) -> str:
        method_id = text(args, "method") or ""
        method = provider_catalogues.methods(provider).get(method_id)
        if method is None:
            return tool_error(f"No method '{method_id}'. Find it with {METHOD_TOOLS[provider][0]}.")
        if method.refused is not None:
            return tool_error(method.refused)
        parameters = json_object(args.get("parameters"))
        body = json_object(args.get("body")) if "body" in args else None
        refusal = provider_catalogues.body_refusal(provider, method, body)
        if refusal is not None:
            return tool_error(refusal)
        try:
            url, query = api_catalogue.request(method, parameters)
            found = await TARGETS[provider].of(args, context)
            assert found is not None
            reach = found.reach
            if (
                context.action.reviewed_card_id
                and args.get("_connection_id") != reach.connection.id
            ):
                raise _Refused("The prepared connection changed; nothing was written.")
            if held_back(reach.connection, method.product):
                raise _Refused(
                    f"No method '{method_id}'. Find it with {METHOD_TOOLS[provider][0]}."
                )
            if not reach.allows(method.product):
                raise _Refused(not_allowed([reach], method.product))
            if method.made_only and not made_by_atlas(
                context, reach, str(parameters.get(method.made_only[0], ""))
            ):
                raise _Refused(method.made_only[1])
            file_id = provider_catalogues.edited_file(provider, method, parameters)
            if method.edits and (gone := await gone_before_call(context, reach, file_id)):
                raise _Refused(gone)
            await _unchanged_since_read(reach, method, file_id, parameters)
            at_once = await _at_once(context, reach, method, file_id, body)
        except (BadCall, NotConnected, _Refused, ProviderError) as error:
            return tool_error(str(error))
        except httpx.HTTPError:
            return tool_error(f"{PROVIDER_NAMES[provider]} didn't answer. Try again in a moment.")
        if not at_once:
            return _propose(
                context, reach, provider, method, url, query, body, text(args, "summary")
            )
        if (
            not method.reads
            and context.run_state.task is not None
            and context.action.reviewed_card_id is None
        ):
            from atlas.tools.action_review import propose

            return propose(
                METHOD_TOOLS[provider][1],
                {**args, "account": reach.account, "_connection_id": reach.connection.id},
                context,
                account=reach.account,
            )
        return await _run(context, reach, method, url, query, body)

    return call


async def _unchanged_since_read(
    reach: Reach, method: Method, file_id: str, parameters: JsonObject
) -> None:
    if microsoft_catalogue.WORKBOOK_ETAG not in method.parameters or method.reads:
        return
    read = str(parameters.get(microsoft_catalogue.WORKBOOK_ETAG, ""))
    if await microsoft.etag(reach, file_id) != read:
        raise _Refused(microsoft_workbooks.CHANGED)


async def _at_once(
    context: ToolContext,
    reach: Reach,
    method: Method,
    file_id: str,
    body: JsonObject | None,
) -> bool:
    if method.id == microsoft_catalogue.MOVES_MAIL:
        deleted_items = await microsoft.deleted_items(reach)
        if str((body or {}).get("destinationId", "")) == deleted_items:
            raise _Refused(microsoft_catalogue.DELETE_REFUSAL)
    if method.reads:
        return True
    if levels.waits_on_its_card(context) or provider_catalogues.destroys(
        reach.connection.provider, method, body
    ):
        return False
    if method.own:
        return True
    if method.edits and reach.connection.provider == "microsoft":
        return await edited_at_once(context, reach, file_id)
    if (
        context.run_state.task is not None
        and context.decision.authority_guard is not None
        and (method.makes or method.edits)
    ):
        return True
    if method.makes is not None:
        # Made in a folder, a file may be seen by whoever shares that folder.
        return "parents" not in (body or {})
    if method.edits:
        return await files.only_the_rep_sees(reach, file_id)
    return False


async def _run(
    context: ToolContext,
    reach: Reach,
    method: Method,
    url: str,
    query: JsonObject,
    body: JsonObject | None,
) -> str:
    try:
        answer = await reach.call(
            lambda token: api_call.call(
                reach.provider.http, token, reach.provider.app, method, url, query, body
            )
        )
    except ProviderError as error:
        return tool_error(str(error), uncertain=not method.reads and may_have_done(error))
    except httpx.HTTPError:
        name = PROVIDER_NAMES[reach.connection.provider]
        return tool_error(
            f"{name} didn't answer. Check the outcome before retrying."
            if not method.reads
            else f"{name} didn't answer. Try again in a moment.",
            uncertain=not method.reads,
        )
    result: JsonObject = {
        "message": f"Called {method.id}."
        if method.reads
        else f"Done: {method.id}. The requested change was made."
    }
    if method.makes is not None:
        field, link = method.makes
        made = str(answer.get(field, ""))
        if made:
            remember_made(
                context.database, reach.connection.id, made, now=context.clock().timestamp()
            )
            result["link"] = link.format(made)
            result["message"] = f"Made the requested file: {result['link']}."
    result |= answered(context, f"{method.id} {url}", answer, _ANSWER_CHARS)
    if "response_cut" in result:
        result["message"] = (
            "The answer is long: its start and end are here. Ask for less when that's all you"
            " need: fields or $select, a smaller page size, a narrower range."
        )
    return json.dumps(result, ensure_ascii=False)


def _propose(
    context: ToolContext,
    reach: Reach,
    provider: str,
    method: Method,
    url: str,
    query: JsonObject,
    body: JsonObject | None,
    summary: str | None,
) -> str:
    if summary is None:
        return tool_error(
            "summary is required for a change: say in plain words what it will do, for the"
            " user's card."
        )
    card = approvals.propose(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.run_state.tool_call_id,
        reach=reach,
        kind=request_kind(provider),
        payload={"method": method.id, "url": url, "query": query, "body": body},
        summary=summary,
        now=context.clock().timestamp(),
    )
    message = f"Proposed: {summary}. It is waiting for the user's approval in Atlas."
    return proposes(
        ProposedCard(card.id),
        json.dumps({"message": message, "approval_id": card.id}, ensure_ascii=False),
    )


def _reaches(context: ToolContext, provider: str) -> list[Reach]:
    return [
        r
        for r in acting(context, reachable_from(context, None))
        if r.connection.provider == provider
    ]


def _reach(context: ToolContext, provider: str, account: str | None, product: str) -> Reach:
    """The account named, or else the first that has `product`: a product Connect Google holds
    back may be on a second account alone."""
    name = PROVIDER_NAMES[provider]
    reaches = _reaches(context, provider)
    if not reaches:
        raise NotConnected(
            f"No {name} account is connected. Ask the user to connect {name} on the Connectors"
            " page."
        )
    having = [r for r in reaches if not held_back(r.connection, product)] or reaches
    if not account:
        return having[0]
    named = next((r for r in reaches if named_by(r, account)), None)
    if named is None:
        raise NotConnected(f"{account} isn't connected at {name}. Connected: {described(reaches)}.")
    if named not in having:
        raise _Refused(
            f"{named.account} doesn't have {product} in Atlas."
            f" Use {' or '.join(r.account for r in having)}."
        )
    return named


def _target(provider: str) -> Target[None]:
    async def find(args: JsonObject, context: ToolContext) -> Found[None] | None:
        method = provider_catalogues.methods(provider).get(text(args, "method") or "")
        if method is None:
            return None
        return Found([_reach(context, provider, text(args, "account"), method.product)], None)

    return Target(
        find, lambda error: str(error) if isinstance(error, (NotConnected, _Refused)) else None
    )


# The account a method call acts through, as the permission gate and the handler both find it.
TARGETS = {provider: _target(provider) for provider in METHOD_TOOLS}


class SearchProviderMethodsParams(BaseModel):
    query: str = Field(description="Required: what the user wants done, in a few words.")
    max_results: int | None = Field(
        default=None,
        description="How many methods to return: 8 when not given, at most 15.",
    )


def _call_params(provider: str) -> type[BaseModel]:
    name, search_tool = PROVIDER_NAMES[provider], METHOD_TOOLS[provider][0]

    class RunProviderMethodParams(BaseModel):
        method: str = Field(description=f"Required: the method's id, as {search_tool} gave it.")
        parameters: dict[str, Any] | None = Field(
            default=None, description="Path and query parameters."
        )
        body: dict[str, Any] | None = Field(
            default=None, description="The request body, if it has one."
        )
        summary: str | None = Field(
            default=None,
            description=(
                "For a change: what it will do, in plain words said to the user"
                ' ("in your Drive", never their name).'
            ),
        )
        account: str | None = Field(
            default=None,
            description=f"Default: the user's first {name} account that can run the method.",
        )

    return RunProviderMethodParams


def _schemas(provider: str) -> tuple[JsonObject, JsonObject]:
    name, covers = PROVIDER_NAMES[provider], provider_catalogues.CATALOGUES[provider].covers
    search = schema_from_model(
        f"Find a {name} API method for something the other tools don't do: {covers}."
        f" Returns methods with their parameters and request body fields; call one with"
        f" {METHOD_TOOLS[provider][1]}. Prefer the dedicated tools for mail, calendars and"
        " files (SearchEmailThreads, ListCalendarEvents, SearchConnectedFiles).",
        SearchProviderMethodsParams,
    )
    call = schema_from_model(
        f"Call a {name} API method found with {METHOD_TOOLS[provider][0]}. A method that only"
        " reads runs at once. Requested ordinary file creation/content edits and private"
        " mailbox organization run within scope. Outbound and protected changes use their"
        " exact action card or existing refusal. An explicit review request keeps an edit"
        " pending until the user decides its card. Verify the actual result before claiming"
        " completion. Returns the method's answer (its start and end when long) and any new"
        " file's link, or the card a change waits on. Not for a method id you haven't found"
        f" with {METHOD_TOOLS[provider][0]}.",
        _call_params(provider),
    )
    return search, call


_NAMESPACES: dict[str, Namespace] = {"google": "google", "microsoft": "microsoft"}
_REQUESTED = {
    "google": "Call a discovered Google method. Reads and requested ordinary edits run "
    "directly; protected effects retain their exact action card or refusal. A method that sends, "
    "invites or shares with people: " + REACHES_PEOPLE,
    "microsoft": "Call a discovered Microsoft method. Reads and supported requested "
    "ordinary edits run directly; protected effects retain review or refusal. A method that "
    "sends, invites or shares with people: " + REACHES_PEOPLE,
}

for _provider in provider_catalogues.CATALOGUES:
    _search_schema, _call_schema = _schemas(_provider)
    _needs = Account(None, provider=_provider)
    _namespace = _NAMESPACES[_provider]
    register(
        METHOD_TOOLS[_provider][0],
        _search_schema,
        _search_tool(_provider),
        needs=_needs,
        namespace=_namespace,
        step=("look", f"through {_provider.capitalize()}"),
        row=None,
    )
    register(
        METHOD_TOOLS[_provider][1],
        _call_schema,
        _call_tool(_provider),
        needs=_needs,
        namespace=_namespace,
        step=("ask", _provider.capitalize()),
        row=(f"Other {_provider.capitalize()} requests", "changes"),
        target=TARGETS[_provider],
        effects=Effects(
            scope_checked=True,
            makes_card=True,
            requested_action=_REQUESTED[_provider],
            auto_review="when its card runs",
        ),
    )
