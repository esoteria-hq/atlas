"""The user's LinkedIn connections into the Rolodex: RPC descriptors."""

from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.rolodex_linkedin import (
    RolodexLinkedinFileParams,
    RolodexLinkedinFileResult,
    RolodexUploadLinkedinParams,
    RolodexUploadLinkedinResult,
)

ROLODEX_UPLOAD_LINKEDIN = MethodContract(
    "rolodex.upload_linkedin",
    RolodexUploadLinkedinParams,
    RolodexUploadLinkedinResult,
    "LinkedIn's Connections.csv, or a part of it with its header (each part after the"
    " first continues the file): kept for a Rolodex reading, which writes each connection"
    " onto pages (below the person's own words; a newer file shows who moved). Answers how"
    " many connections the part holds. An empty or too large part is refused (invalid"
    " params, in the user's words).",
)
ROLODEX_LINKEDIN_FILE = MethodContract(
    "rolodex.linkedin_file",
    RolodexLinkedinFileParams,
    RolodexLinkedinFileResult,
    "The last LinkedIn connections file handed in: when, about how many connections it held,"
    " and whether it is over three months old.",
)

LINKEDIN_METHODS = (
    ROLODEX_UPLOAD_LINKEDIN,
    ROLODEX_LINKEDIN_FILE,
)
