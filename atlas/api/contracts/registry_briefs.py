"""Briefs and documents over /ws, and the first discovery Home shows."""

from atlas.api.contracts.briefs import (
    BriefConfigureParams,
    BriefParams,
    BriefRunResult,
    BriefSettings,
    DocumentChangeParams,
    DocumentGetResult,
    DocumentListResult,
    DocumentParams,
    DocumentReadResult,
    EmptyParams,
)
from atlas.api.contracts.discovery import (
    DiscoveryParams,
    DiscoverySeenParams,
    DiscoverySeenResult,
    DiscoveryStatus,
)
from atlas.api.contracts.registry_types import MethodContract

DISCOVERY_STATUS = MethodContract(
    "discovery.status",
    DiscoveryParams,
    DiscoveryStatus,
    "Read initial-discovery coverage and useful findings.",
)
DISCOVERY_SEEN = MethodContract(
    "discovery.seen",
    DiscoverySeenParams,
    DiscoverySeenResult,
    "Record actual Home visibility of a useful discovery.",
)
BRIEF_SETTINGS = MethodContract(
    "brief.settings",
    EmptyParams,
    BriefSettings,
    "Read built-in brief switches and delivery time.",
)
BRIEF_CONFIGURE = MethodContract(
    "brief.configure",
    BriefConfigureParams,
    BriefSettings,
    "Change built-in brief switches or morning delivery time.",
)
BRIEF_GENERATE = MethodContract(
    "brief.generate",
    BriefParams,
    BriefRunResult,
    "Generate a fresh brief using the effective skill.",
)
DOCUMENT_LIST = MethodContract(
    "document.list",
    EmptyParams,
    DocumentListResult,
    "List retained briefs.",
)
DOCUMENT_GET = MethodContract(
    "document.get",
    DocumentParams,
    DocumentGetResult,
    "Read a retained brief.",
)
DOCUMENT_READ = MethodContract(
    "document.read",
    DocumentChangeParams,
    DocumentReadResult,
    "Mark a retained brief read.",
)

BRIEF_METHODS = (
    DISCOVERY_STATUS,
    DISCOVERY_SEEN,
    BRIEF_SETTINGS,
    BRIEF_CONFIGURE,
    BRIEF_GENERATE,
    DOCUMENT_LIST,
    DOCUMENT_GET,
    DOCUMENT_READ,
)
