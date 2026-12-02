"""Each computer's Execution setting's RPC descriptors."""

from atlas.api.contracts.mac_execution import (
    MacExecutionEntry,
    MacExecutionListParams,
    MacExecutionListResult,
    MacExecutionSetParams,
)
from atlas.api.contracts.registry_types import MethodContract

MAC_EXECUTION_LIST = MethodContract(
    "mac_execution.list",
    MacExecutionListParams,
    MacExecutionListResult,
    "Every computer Atlas has seen with Commands switched on, the one seen last first, each"
    " with its Execution setting: ask (Ask every time, until the user changes it), always"
    " (Always allow) or never (Never allow).",
)
MAC_EXECUTION_SET = MethodContract(
    "mac_execution.set",
    MacExecutionSetParams,
    MacExecutionEntry,
    "The user changes a computer's Execution setting. A computer Atlas has never seen with"
    " Commands switched on is refused (invalid params).",
)

MAC_EXECUTION_METHODS = (
    MAC_EXECUTION_LIST,
    MAC_EXECUTION_SET,
)
