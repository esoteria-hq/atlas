"""Coding harness Settings RPC descriptors."""

from atlas.api.contracts.coding_harnesses import (
    CodingHarnessesReadParams,
    CodingHarnessesView,
    CodingHarnessRemoveParams,
    CodingHarnessSaveParams,
    CodingHarnessSetDefaultParams,
)
from atlas.api.contracts.registry_types import MethodContract

CODING_HARNESS_READ = MethodContract(
    "coding_harness.read",
    CodingHarnessesReadParams,
    CodingHarnessesView,
    "Read the user's coding harnesses (built-in OpenCode, Pi, any enabled closed-source agents,"
    " and configured open-source ACP harnesses), the default harness and run location, and"
    " quick-fill ACP presets.",
)
CODING_HARNESS_SET_DEFAULT = MethodContract(
    "coding_harness.set_default",
    CodingHarnessSetDefaultParams,
    CodingHarnessesView,
    "Set the default coding harness and optionally its remembered run location (mac or"
    " cloud_computer).",
)
CODING_HARNESS_SAVE = MethodContract(
    "coding_harness.save",
    CodingHarnessSaveParams,
    CodingHarnessesView,
    "Validate and save (create or update) a user-configured open-source ACP coding harness.",
)
CODING_HARNESS_REMOVE = MethodContract(
    "coding_harness.remove",
    CodingHarnessRemoveParams,
    CodingHarnessesView,
    "Remove a user-configured ACP coding harness and revert the default to Atlas's coding agent"
    " if it was selected.",
)

CODING_HARNESS_METHODS = (
    CODING_HARNESS_READ,
    CODING_HARNESS_SET_DEFAULT,
    CODING_HARNESS_SAVE,
    CODING_HARNESS_REMOVE,
)
