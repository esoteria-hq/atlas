"""Whether the user's own Claude Code is signed in to a Claude plan
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md)."""

import asyncio
import logging
from pathlib import Path

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKError,
    CLINotFoundError,
    ResultMessage,
    SystemMessage,
)
from pydantic import SecretStr

from atlas import paths
from atlas.harness import claude_subscription
from atlas.harness.claude_subscription import ClaudeSignIn, SignIn
from atlas.harness.claude_turns import open_session

logger = logging.getLogger(__name__)

INSTRUCTIONS = "Answer with one word."
QUESTION = "Say OK."
# The smallest model on every Claude plan, so the check spends as little of the plan as it can.
_MODEL = "haiku"
_WAIT_SECONDS = 60.0
_ON_AN_API_KEY = frozenset({"/login managed key", "ANTHROPIC_API_KEY", "apiKeyHelper"})
_SIGNED_IN_AT_A_LIMIT = frozenset({"rate_limit", "billing_error"})


async def signed_in(claude: Path, sign_in: ClaudeSignIn) -> SignIn:
    """One turn on `claude`, the user's own Claude Code, signed in as `sign_in` says: whether it
    ran on a Claude plan, and what kept it from it."""
    options = ClaudeAgentOptions(
        system_prompt=INSTRUCTIONS,
        tools=[],
        strict_mcp_config=True,
        setting_sources=[],
        max_turns=1,
        model=_MODEL,
        env=claude_subscription.environment(sign_in),
        extra_args={"no-session-persistence": None},
        cwd=paths.atlas_home(),
        cli_path=claude,
    )
    source: object = None
    error: str | None = None
    failed = False
    try:
        async with asyncio.timeout(_WAIT_SECONDS), open_session(options) as client:
            await client.query(QUESTION)
            async for message in client.receive_response():
                match message:
                    case SystemMessage(subtype="init"):
                        source = message.data.get("apiKeySource")
                    case AssistantMessage(error=said) if said is not None:
                        error = said
                    case ResultMessage(is_error=True):
                        failed = True
                    case _:
                        pass
    except CLINotFoundError:
        return "not-installed"
    except (ClaudeSDKError, TimeoutError) as broke:
        logger.warning("the Claude sign-in check broke: %s", type(broke).__name__)
        return "unreached"
    logger.info("Claude sign-in check: apiKeySource=%s error=%s", source, error)
    # Signed out, Claude Code answers authentication_failed while its init still reports `none`.
    if error == "authentication_failed":
        match sign_in:
            case SecretStr():
                return "token-refused"
            case "atlas":
                return "atlas-signed-out"
            case "program":
                return "not-signed-in"
    if source in _ON_AN_API_KEY:
        return "atlas-api-account" if sign_in == "atlas" else "api-account"
    if failed and error not in _SIGNED_IN_AT_A_LIMIT:
        return "unreached"
    return "signed-in"
