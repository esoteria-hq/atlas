"""Playbooks over /ws: list, inspect, adopt, configure, and check adoption status."""

from atlas.api.contracts.playbooks import (
    PlaybookAdoptParams,
    PlaybookAdoptResult,
    PlaybookConfigureParams,
    PlaybookConfigureResult,
    PlaybookInspectParams,
    PlaybookInspectResult,
    PlaybookListParams,
    PlaybookListResult,
    PlaybookStatusParams,
    PlaybookStatusResult,
)
from atlas.api.contracts.registry_types import MethodContract

PLAYBOOK_LIST = MethodContract(
    "playbook.list",
    PlaybookListParams,
    PlaybookListResult,
    "List available adoptable Playbooks and whether each is adopted.",
)
PLAYBOOK_INSPECT = MethodContract(
    "playbook.inspect",
    PlaybookInspectParams,
    PlaybookInspectResult,
    "Inspect one adoptable Playbook's metadata, guardrails, and live instructions.",
)
PLAYBOOK_ADOPT = MethodContract(
    "playbook.adopt",
    PlaybookAdoptParams,
    PlaybookAdoptResult,
    "Adopt a Playbook by creating a linked routine (paused by default) and saving preferences.",
)
PLAYBOOK_CONFIGURE = MethodContract(
    "playbook.configure",
    PlaybookConfigureParams,
    PlaybookConfigureResult,
    "Update personal preferences or working state for an adopted Playbook.",
)
PLAYBOOK_STATUS = MethodContract(
    "playbook.status",
    PlaybookStatusParams,
    PlaybookStatusResult,
    "Show adopted Playbooks, their live versions, routine state, and hourly routine rate usage.",
)

PLAYBOOK_METHODS = (
    PLAYBOOK_LIST,
    PLAYBOOK_INSPECT,
    PLAYBOOK_ADOPT,
    PLAYBOOK_CONFIGURE,
    PLAYBOOK_STATUS,
)
