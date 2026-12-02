"""Skills over /ws: the library, and teaching Atlas a new one."""

from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.skills import (
    SkillChangeResult,
    SkillEnableParams,
    SkillImportParams,
    SkillListParams,
    SkillListResult,
    SkillReadParams,
    SkillReadResult,
    SkillRemoveParams,
)
from atlas.api.contracts.teaching import (
    TeachingChangeParams,
    TeachingListParams,
    TeachingListResult,
    TeachingParams,
    TeachingStartParams,
    TeachingView,
)

TEACHING_START = MethodContract(
    "teaching.start",
    TeachingStartParams,
    TeachingView,
    "Start an explicit cloud demonstration.",
)
TEACHING_GET = MethodContract(
    "teaching.get",
    TeachingParams,
    TeachingView,
    "Read a retained demonstration.",
)
TEACHING_LIST = MethodContract(
    "teaching.list",
    TeachingListParams,
    TeachingListResult,
    "List retained demonstrations.",
)
TEACHING_FINISH = MethodContract(
    "teaching.finish",
    TeachingChangeParams,
    TeachingView,
    "Stop recording: Atlas learns the task from the video in the demonstration's chat.",
)
TEACHING_CANCEL = MethodContract(
    "teaching.cancel",
    TeachingChangeParams,
    TeachingView,
    "Discard recording: the video is deleted.",
)
SKILL_LIST = MethodContract(
    "skill.list",
    SkillListParams,
    SkillListResult,
    "List product skills.",
)
SKILL_READ = MethodContract(
    "skill.read",
    SkillReadParams,
    SkillReadResult,
    "Inspect a skill.",
)
SKILL_ENABLE = MethodContract(
    "skill.enable",
    SkillEnableParams,
    SkillChangeResult,
    "Enable or disable a skill.",
)
SKILL_IMPORT = MethodContract(
    "skill.import",
    SkillImportParams,
    SkillChangeResult,
    "Import a personal skill package.",
)
SKILL_REMOVE = MethodContract(
    "skill.remove",
    SkillRemoveParams,
    SkillChangeResult,
    "Remove a personal skill or disable a bundled one.",
)

SKILL_METHODS = (
    TEACHING_START,
    TEACHING_GET,
    TEACHING_LIST,
    TEACHING_FINISH,
    TEACHING_CANCEL,
    SKILL_LIST,
    SKILL_READ,
    SKILL_ENABLE,
    SKILL_IMPORT,
    SKILL_REMOVE,
)
