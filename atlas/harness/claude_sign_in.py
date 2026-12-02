"""Whether the user's own Claude Code is signed in to a Claude plan, asked as Settings › Model
chooses their Claude subscription: the smallest real turn on it (no tools, a one-word answer, the
smallest model) read for the sign-in it ran on. Atlas never reads Claude Code's login, only what
the turn says of it: signed out, it answers `authentication_failed` while its init still reports
`apiKeySource: none`; on an API key the init names the key's source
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
from atlas.harness.claude_subscription import SignIn
from atlas.harness.claude_turns import open_session

logger = logging.getLogger(__name__)

INSTRUCTIONS = "Answer with one word."
QUESTION = "Say OK."
# The smallest model on every Claude plan, so the check spends as little of the plan as it can.
_MODEL = "haiku"
# The turn takes two seconds signed in; a slow network gets far longer before it reads unreached.
_WAIT_SECONDS = 60.0
# The sign-ins Claude Code reports that bill an API account instead of a Claude plan.
_ON_AN_API_KEY = frozenset({"/login managed key", "ANTHROPIC_API_KEY", "apiKeyHelper"})
# Claude's errors that still mean it is signed in: the plan has reached its usage limit.
_SIGNED_IN_AT_A_LIMIT = frozenset({"rate_limit", "billing_error"})


async def signed_in(claude: Path, token: SecretStr | None) -> SignIn:
    """One turn on `claude`, the user's own Claude Code, signed in with `token` when one is given,
    else with its own sign-in: whether it ran on a Claude plan, and what kept it from it."""
    options = ClaudeAgentOptions(
        system_prompt=INSTRUCTIONS,
        tools=[],
        strict_mcp_config=True,
        setting_sources=[],
        max_turns=1,
        model=_MODEL,
        env=claude_subscription.environment(token),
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
    if error == "authentication_failed":
        return "token-refused" if token else "not-signed-in"
    if source in _ON_AN_API_KEY:
        return "api-account"
    if failed and error not in _SIGNED_IN_AT_A_LIMIT:
        return "unreached"
    return "signed-in"
