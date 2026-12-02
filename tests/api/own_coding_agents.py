"""The developer switching the user's own coding agents on or off in config.yaml (`coding_agents:`),
as a legal OK for each lets them: both are off until then."""

from atlas import paths


def switch_on(*agents: str) -> None:
    """Only `agents` of the user's own are on from now on (each of them by default); a later call
    replaces an earlier one."""
    named = agents or ("claude_code", "codex")
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    with paths.config_file().open("a") as config:
        config.write("coding_agents:\n" + "".join(f"  {agent}: on\n" for agent in named))


def switch_off() -> None:
    """Both of the user's own coding agents are off from now on."""
    with paths.config_file().open("a") as config:
        config.write("coding_agents: {}\n")
