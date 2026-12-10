"""Safety & spend over /ws: read status, emergency stop/resume, and rolling USD spend caps."""

from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.safety import (
    SafetyEmergencyResumeParams,
    SafetyEmergencyStopParams,
    SafetyEmergencyStopResult,
    SafetyReadParams,
    SafetySetSpendCapsParams,
    SafetyState,
)

SAFETY_READ = MethodContract(
    "safety.read",
    SafetyReadParams,
    SafetyState,
    "Read emergency stop state and rolling hourly and daily USD spend against configured caps.",
)
SAFETY_EMERGENCY_STOP = MethodContract(
    "safety.emergency_stop",
    SafetyEmergencyStopParams,
    SafetyEmergencyStopResult,
    "Engage the global emergency stop and cancel active tasks and live runs.",
)
SAFETY_EMERGENCY_RESUME = MethodContract(
    "safety.emergency_resume",
    SafetyEmergencyResumeParams,
    SafetyState,
    "Release the global emergency stop so Atlas can run again.",
)
SAFETY_SET_SPEND_CAPS = MethodContract(
    "safety.set_spend_caps",
    SafetySetSpendCapsParams,
    SafetyState,
    "Save rolling hourly and daily USD spend caps in the profile configuration.",
)

SAFETY_METHODS = (
    SAFETY_READ,
    SAFETY_EMERGENCY_STOP,
    SAFETY_EMERGENCY_RESUME,
    SAFETY_SET_SPEND_CAPS,
)
