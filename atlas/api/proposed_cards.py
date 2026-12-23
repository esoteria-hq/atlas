"""The API's desk for the card a run's call proposed (`DeskCards`, the production adapter of
`tools.tool_context.CardDesk`): it applies the action decision on that card
(`tools.actions.apply_proposed`)."""

import json
import logging
import sqlite3

from atlas.api.approval_cards import ApprovalDesk
from atlas.api.one_reply import keep_one_reply
from atlas.api.rolodex_changes import RolodexFollowers
from atlas.approvals import approvals
from atlas.connections import custom_mcp as custom_mcp_conn
from atlas.harness.code_external_acp import AcpMcpServer
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import CredentialsShut, load_tokens
from atlas.store import custom_mcp
from atlas.tools.actions import apply_proposed
from atlas.tools.proposed_cards import Proposal
from atlas.tools.registry import ToolContext, tool_error

logger = logging.getLogger(__name__)


async def load_connected_acp_mcp_servers(
    database: sqlite3.Connection,
    *,
    now: float,
    include_stdio: bool,
    providers: Providers | None = None,
) -> tuple[AcpMcpServer, ...]:
    """Load connected Atlas `custom_mcp` servers with sealed stdio env and HTTP/OAuth tokens."""
    loaded: list[AcpMcpServer] = []
    for saved in custom_mcp.listing(database):
        if saved.state != "connected":
            continue
        if saved.transport == "stdio":
            if not include_stdio or not saved.command.strip():
                continue
            try:
                env_map = custom_mcp_conn.load_stdio_env(saved)
            except (ValueError, OSError, CredentialsShut) as error:
                logger.warning("skipping stdio MCP %s for ACP: %s", saved.name, error)
                continue
            loaded.append(
                AcpMcpServer(
                    name=saved.name,
                    transport="stdio",
                    command=saved.command,
                    args=saved.args,
                    env=tuple(sorted(env_map.items())),
                )
            )
            continue
        if not saved.url.strip():
            continue
        access = ""
        if saved.auth != "anonymous":
            try:
                if providers is not None:
                    access = await custom_mcp_conn.token(database, providers, saved, now)
                else:
                    stored = load_tokens(saved.credential_id)
                    access = stored.access_token if stored is not None else ""
            except (ValueError, OSError, CredentialsShut) as error:
                logger.warning("skipping HTTP MCP %s for ACP: %s", saved.name, error)
                continue
        headers = (("Authorization", f"Bearer {access}"),) if access else ()
        transport = "sse" if saved.transport == "sse" else "http"
        loaded.append(
            AcpMcpServer(name=saved.name, transport=transport, url=saved.url, headers=headers)
        )
    return tuple(loaded)


class DeskCards:
    """The run's `CardDesk`, on the profile's approval desk and its Rolodex followers."""

    def __init__(self, followers: RolodexFollowers, desk: ApprovalDesk) -> None:
        self._followers = followers
        self._desk = desk

    async def apply(self, proposal: Proposal, output: str, context: ToolContext) -> str:
        return await apply_proposed(proposal, output, context, self)

    def typed_yes(self, card_id: str) -> str:
        """On its way, its outcome heard with the card; or the refusal, the card still
        waiting."""
        try:
            card = self._desk.typed_yes(card_id)
        except approvals.CardRefused as refused:
            return tool_error(f"{refused} The draft still waits for the user's Send.")
        return json.dumps(
            {
                "status": "sending",
                "message": f"Sending on the user's word: {card.summary}.",
                "next": "It goes exactly as its card showed it; how it went comes with the card. "
                "Don't send it again.",
            },
            ensure_ascii=False,
        )

    def request_card(self, card_id: str) -> None:
        self._desk.publications.request(card_id)

    def publish_card(self, card_id: str) -> None:
        self._desk.publications.update(card_id)

    async def load_mcp_servers(
        self, database: sqlite3.Connection, *, now: float, include_stdio: bool
    ) -> tuple[AcpMcpServer, ...]:
        return await load_connected_acp_mcp_servers(
            database, now=now, include_stdio=include_stdio, providers=self._desk.using.providers
        )

    def settled(self, output: str, context: ToolContext, *, waiting: bool) -> str:
        result = keep_one_reply(self._desk, output, context) if waiting else output
        self._followers.check()
        self._desk.look_for_sent(context.session_id, context.run_state.tool_call_id)
        return result
