"""The user's money apps: `ListFinanceActions` lists the actions of Atlas's catalogue for each
finance app the user connected (and the profile hasn't switched off), with their arguments, and
`RunFinanceRead` runs one of an app's reads at once, on every account the user connected there or
the one named; both in chat, Compose, proactive and child runs. Each account's answer names it,
carries its amounts as `{amount_minor, currency, display}` and is cut to size (saved whole); an
account that fails is named under `problems` while the others answer. `ProposeFinanceChange`, in
chat and routines only, proposes one of an app's changes on a Finance card (`finance.write`,
`approvals.finance_cards`) in one account and returns at once: nothing changes before the rep's
Approve, whatever ran it. An action off the catalogue, one of the other kind, or arguments that
don't fit its schema are refused before the provider hears of it
(docs/adr/2026-10-12-every-finance-change-waits-for-a-finance-card.md); so is any change in an app
Atlas only reads (Mercury, Expensify, Navan for now), and any ask to move money, which Atlas never
does. The action decision refuses every one of these tools, before it runs, in the Round's work:
the Round, the tidy-up, the settle and the one-time items cleanup, their Subagents, and the work
they started that the user hasn't made theirs (`unasked_money`,
docs/adr/2026-11-18-the-round-never-reads-money-apps.md)."""

import json

import httpx

from atlas.approvals import approvals, finance_cards
from atlas.config import FINANCE_SWITCHES, finance_switched_on
from atlas.connections.finance_accounts import finance_reaches
from atlas.connections.reach import NO_FINANCE, Reach
from atlas.integrations import finance_catalogue
from atlas.integrations.errors import ProviderError
from atlas.integrations.finance_catalogue import BadArguments, Catalogue, FinanceAction
from atlas.source_refs import record_source
from atlas.store.connections import PROVIDER_NAMES
from atlas.tools.arguments import text
from atlas.tools.call_targets import NAMED_ACCOUNT, CallAction, Found, Target
from atlas.tools.connected import acting, using
from atlas.tools.proposed_cards import ProposedCard, proposes
from atlas.tools.registry import Account, Effects, JsonObject, ToolContext, register, tool_error
from atlas.tools.saved import answered
from atlas.tools.skill_guides import usage_guides

# How much of a read's answers is sent to the model, shared by its accounts; more is saved whole.
_ANSWER_CHARS = 30_000
# Shown a change only where the run can propose one.
_CHANGE_TOOL = "ProposeFinanceChange"


class Refused(Exception):
    """The call can't be made as asked; the message tells the model why."""


def _provider(app: str | None) -> str:
    """The finance provider `app` names, by its id or its name ("Brex"). Raises Refused."""
    wanted = (app or "").strip().lower()
    for provider in FINANCE_SWITCHES:
        if wanted in (provider, PROVIDER_NAMES[provider].lower()):
            return provider
    known = ", ".join(PROVIDER_NAMES[provider] for provider in FINANCE_SWITCHES)
    raise Refused(f"{app or 'That'} isn't a finance app Atlas knows: {known}.")


def connected(context: ToolContext, provider: str) -> list[Reach]:
    """The user's accounts at `provider`. Raises Refused when it is switched off or none is."""
    name = PROVIDER_NAMES[provider]
    if not finance_switched_on(provider):
        raise Refused(f"{name} isn't switched on for this Atlas.")
    reaches = [
        r
        for r in acting(context, finance_reaches(using(context)))
        if r.connection.provider == provider
    ]
    if not reaches:
        raise Refused(
            f"{name} isn't connected. Ask the user to connect {name} on the Connectors page, under"
            " Finance."
        )
    return reaches


def action_accounts(args: JsonObject, context: ToolContext) -> list[Reach]:
    """The requested finance app's accounts, with its own account aliases applied, which a
    call's target finds once (`ACCOUNTS`). Raises Refused when the app or named account is
    unavailable."""
    return named(connected(context, _provider(text(args, "app"))), text(args, "account"))


async def _found_accounts(args: JsonObject, context: ToolContext) -> Found[None]:
    """The finance app's accounts the call names (`action_accounts`)."""
    return Found(action_accounts(args, context), None)


# The accounts a finance call works in, found once: a read's every one, a change's one (a change
# naming several acts in none, and asks which). Its level applies there, and it goes there.
ACCOUNTS = Target(_found_accounts, lambda error: str(error) if isinstance(error, Refused) else None)


class _Listed:
    """The accounts ListFinanceActions lists the actions of: the app's named (`ACCOUNTS`), else
    every finance account its arguments name."""

    async def calls(
        self, name: str, args: JsonObject, context: ToolContext
    ) -> list[CallAction] | str:
        target = ACCOUNTS if text(args, "app") else NAMED_ACCOUNT
        return await target.calls(name, args, context)


async def _accounts(args: JsonObject, context: ToolContext) -> list[Reach]:
    """The accounts the call works in (`ACCOUNTS`), as the permission gate found them. Raises
    Refused."""
    found = await ACCOUNTS.of(args, context)
    return found.reaches if found else []


def _catalogue(reach: Reach) -> Catalogue:
    return reach.finance().catalogue


async def _actions(args: JsonObject, context: ToolContext) -> str:
    reaches = finance_reaches(using(context))
    try:
        if text(args, "app"):
            reaches = connected(context, _provider(text(args, "app")))
    except Refused as refused:
        return tool_error(str(refused))
    if not reaches:
        return tool_error(NO_FINANCE)
    kinds = {"read", "change"} if _CHANGE_TOOL in context.offered else {"read"}
    providers = list(dict.fromkeys(reach.connection.provider for reach in reaches))
    apps: list[JsonObject] = []
    actions: list[JsonObject] = []
    for provider in providers:
        accounts = [r for r in reaches if r.connection.provider == provider]
        apps.append(
            {
                "app": provider,
                "name": PROVIDER_NAMES[provider],
                "accounts": [account_name(r) for r in accounts],
            }
        )
        offered = [a for a in _catalogue(accounts[0]).actions if a.kind in kinds]
        found = finance_catalogue.search(offered, text(args, "query") or "")
        actions += [finance_catalogue.described(provider, action) for action in found]
    message = f"{len(actions)} actions. Run a read with RunFinanceRead" + (
        "; propose a change with ProposeFinanceChange." if "change" in kinds else "."
    )
    return json.dumps(
        {
            "apps": apps,
            "actions": actions,
            "usage_guides": usage_guides(context, providers),
            "message": message,
        },
        ensure_ascii=False,
    )


def _action(reach: Reach, args: JsonObject) -> FinanceAction:
    """The catalogue's action `args` names. Raises Refused."""
    name = PROVIDER_NAMES[reach.connection.provider]
    action_name = text(args, "action") or ""
    action = _catalogue(reach).action(action_name)
    if action is None:
        raise Refused(
            f"{name} has no action {action_name}, and Atlas never calls anything off its list."
            " Find one with ListFinanceActions."
        )
    return action


async def _read(args: JsonObject, context: ToolContext) -> str:
    try:
        reaches = await _accounts(args, context)
        provider = reaches[0].connection.provider
        action = _action(reaches[0], args)
        name = PROVIDER_NAMES[provider]
        if action.kind != "read":
            raise Refused(f"{action.name} changes {name}, and RunFinanceRead only reads.")
        arguments = finance_catalogue.checked(action, args.get("arguments") or {})
    except (Refused, BadArguments) as refused:
        return tool_error(str(refused))
    share = _ANSWER_CHARS // len(reaches)
    accounts: list[JsonObject] = []
    problems: list[JsonObject] = []
    for reach in reaches:
        account = described_accounts([reach])
        try:
            answer = await reach.finance().read(reach, action.name, arguments)
        except ProviderError as error:
            problems.append({"account": account, "problem": str(error)})
            continue
        except httpx.HTTPError:
            problems.append({"account": account, "problem": f"{name} didn't answer."})
            continue
        if context.task and context.task.toolset == "financial":
            record_source(
                connection_id=reach.connection.id,
                provider=reach.connection.provider,
                account=reach.account,
                kind="financial account",
            )
        title = f"{name} {action.name} {account}"
        accounts.append({"account": account, **answered(context, title, answer, share)})
    if not accounts:
        return tool_error(f"No {name} account answered.", problems=problems)
    result: JsonObject = {
        "message": f"Read {action.name} in {name}: {', '.join(a['account'] for a in accounts)}.",
        "app": provider,
        "action": action.name,
        "accounts": accounts,
    }
    if problems:
        result["problems"] = problems
    return json.dumps(result, ensure_ascii=False)


async def _change(args: JsonObject, context: ToolContext) -> str:
    try:
        provider = _provider(text(args, "app"))
    except Refused as refused:
        return tool_error(str(refused))
    name = PROVIDER_NAMES[provider]
    try:
        reaches = await _accounts(args, context)
        _never_made(_catalogue(reaches[0]), name, text(args, "action") or "")
        if len(reaches) > 1:
            raise Refused(f"Say which {name} account. Connected: {described_accounts(reaches)}.")
        [reach] = reaches
        action = _action(reach, args)
        if action.kind != "change":
            raise Refused(f"{action.name} only reads {name}: run it with RunFinanceRead.")
        arguments = finance_catalogue.checked(action, args.get("arguments") or {})
        payload = await finance_cards.proposing(reach, action, arguments)
    except (Refused, BadArguments, finance_cards.NothingToChange) as refused:
        return tool_error(str(refused))
    except ProviderError as error:
        return tool_error(f"Atlas couldn't read what it would change: {error} No card was made.")
    except httpx.HTTPError:
        return tool_error(f"{name} didn't answer, so no card was made.")
    card = approvals.propose(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        reach=reach,
        account=account_name(reach),
        kind="finance.write",
        payload=payload,
        summary=finance_cards.summary(payload),
        now=context.clock().timestamp(),
    )
    message = (
        f"Proposed: “{card.summary}” in {described_accounts([reach])} is waiting for the user's"
        f" yes in Atlas. Nothing has changed in {name}: don't say it's done."
    )
    result: JsonObject = {"approval_id": card.id, "message": message}
    if payload["warnings"]:
        result["warnings"] = payload["warnings"]
    return proposes(ProposedCard(card.id), json.dumps(result, ensure_ascii=False))


def _never_made(catalogue: Catalogue, name: str, action_name: str) -> None:
    """Refuses a change Atlas never makes in the app `name`: one off its catalogue that moves
    money, or any where its catalogue holds no change. Raises Refused."""
    if catalogue.action(action_name) is None and finance_catalogue.moves_money(action_name):
        raise Refused(
            f"Atlas never moves money between bank accounts, whatever the ask: do it in {name}."
        )
    if not catalogue.changes:
        raise Refused(
            catalogue.no_changes or f"Atlas never changes anything in {name}: do it in {name}."
        )


def named(reaches: list[Reach], account: str | None) -> list[Reach]:
    """Every account, or the one named by its address, its name, or (one in an organisation or
    company: QuickBooks', Xero's) that organisation's name or the account as listed. Raises
    Refused."""
    if not account:
        return reaches
    wanted = account.strip().lower()

    def names(reach: Reach) -> set[str]:
        given = {
            reach.account,
            reach.connection.name,
            account_name(reach),
            described_accounts([reach]),
        }
        return {name.lower() for name in given} | ({reach.crm.name.lower()} if reach.crm else set())

    found = [r for r in reaches if wanted in names(r)]
    if not found:
        raise Refused(f"{account} isn't connected. Connected: {described_accounts(reaches)}.")
    return found


def account_name(reach: Reach) -> str:
    """The account as the rep and model know it: its address (or name), with the organisation or
    company it is in where it is in one (QuickBooks', Xero's), so a rep's two Xero organisations
    are told apart."""
    address = reach.account or reach.connection.name
    return f"{address} ({reach.crm.name})" if reach.crm else address


def described_accounts(reaches: list[Reach]) -> str:
    """The accounts as the model reads them: `address (App)`, or `address (App, Organisation)`
    for one in an organisation or company; comma-separated."""
    return ", ".join(
        f"{r.account or r.connection.name} ({PROVIDER_NAMES[r.connection.provider]}"
        + (f", {r.crm.name})" if r.crm else ")")
        for r in reaches
    )


_APP = {
    "type": "string",
    "description": "The finance app, as ListFinanceActions names it, such as brex or mercury.",
}

register(
    "ListFinanceActions",
    {
        "description": (
            "List what Atlas can do in the user's connected finance apps (invoices and payments,"
            " card spend, expenses, trips, accounts). Returns each app with its accounts, and"
            " each action with its arguments' JSON schema. Then run a read with RunFinanceRead."
            " Not for buying something with a card (RequestCardPurchase)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "app": {**_APP, "description": "Only this app's actions."},
                "query": {"type": "string", "description": "What the user wants, in a few words."},
            },
        },
    },
    _actions,
    needs=Account("finance"),
    namespace="finance",
    step=("check", "what Atlas can do in your finance apps"),
    row=("See what it can do", "reads"),
    target=_Listed(),
)
register(
    "RunFinanceRead",
    {
        "description": (
            "Run a read from ListFinanceActions in one of the user's finance apps, at once, on"
            " every account the user connected there unless one is named. Returns each account's"
            " answer, named; amounts come as amount_minor (the currency's minor units), currency"
            " and a display string to quote. An account that failed is listed under problems: say"
            " so. Not for a change (ProposeFinanceChange)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "app": _APP,
                "account": {
                    "type": "string",
                    "description": "One account's address. Default: every account in the app.",
                },
                "action": {"type": "string", "description": "The action's name."},
                "arguments": {"type": "object", "description": "As the action's schema says."},
            },
            "required": ["app", "action"],
        },
    },
    _read,
    needs=Account("finance"),
    namespace="finance",
    step=("read", "your finance apps"),
    status="reading",
    row=("Read accounts", "reads"),
    target=ACCOUNTS,
)
register(
    "ProposeFinanceChange",
    {
        "description": (
            "Propose one change from ListFinanceActions in one of the user's finance apps (an"
            " invoice sent, a refund, a memo on a card expense). Every finance change waits for the"
            " user: this only puts a Finance card in front of them, showing the account, the record"
            " as it stands and the change, and nothing changes until they press its yes. Tell the"
            " user the card is waiting; never say it was done. To change the card, propose a new"
            " one. Atlas never moves money between bank accounts, and changes nothing in an app"
            " whose actions are all reads. Returns the card's approval_id and any warnings. Not"
            " for a read (RunFinanceRead) or a purchase with a card (RequestCardPurchase)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "app": _APP,
                "account": {
                    "type": "string",
                    "description": "The account's address, when the user connected several.",
                },
                "action": {"type": "string", "description": "The change's name."},
                "arguments": {"type": "object", "description": "As the action's schema says."},
            },
            "required": ["app", "action", "arguments"],
        },
    },
    _change,
    needs=Account("finance"),
    namespace="finance",
    step=("prepare", "a finance change for your approval"),
    effects=Effects(makes_card=True, always_asks=True),
    row=("Make changes", "changes"),
    target=ACCOUNTS,
)
