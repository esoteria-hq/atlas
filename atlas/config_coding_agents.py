"""Which of the user's own coding agents config.yaml switches on, each off until a legal OK for it
(docs/adr/2026-11-13-the-users-own-coding-agents-are-off-until-a-legal-ok.md):

    coding_agents:               # the user's own: default off
      claude_code: on            # their Claude Code (and codex: their Codex), cloud and Mac alike
"""

from atlas import paths
from atlas.coding_agent_kinds import USERS, UsersAgent
from atlas.config_file import load, section


def users_coding_agents_on() -> tuple[UsersAgent, ...]:
    """The user's own coding agents `coding_agents:` switches on, in `USERS`' order; each is off
    unless set to on. Read on every call, so a switch needs no restart."""
    switches = section(load(paths.config_file()), "coding_agents")
    return tuple(agent for agent in USERS if switches.get(agent) is True)
