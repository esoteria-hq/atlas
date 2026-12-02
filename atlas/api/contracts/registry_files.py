"""What Atlas made over /ws: its files, shares, Canvases and documents."""

from atlas.api.contracts.artifacts import (
    ArtifactChangeParams,
    ArtifactDeleteResult,
    ArtifactDriveResult,
    ArtifactGetResult,
    ArtifactListParams,
    ArtifactListResult,
    ArtifactParams,
    ArtifactPreviewResult,
    ArtifactPublishParams,
    ArtifactReadParams,
    ArtifactReadResult,
    ArtifactSheetsResult,
    ArtifactTextResult,
)
from atlas.api.contracts.canvases import (
    CanvasGetResult,
    CanvasImageParams,
    CanvasImageResult,
    CanvasParams,
    CanvasRefreshResult,
)
from atlas.api.contracts.docs import DocGetResult, DocParams, DocSaveParams, DocSaveResult
from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.shares import (
    ShareCreateParams,
    ShareCreateResult,
    ShareListResult,
    ShareRevokeParams,
    ShareRevokeResult,
    ShareTarget,
)

ARTIFACT_TEXT = MethodContract(
    "artifact.text",
    ArtifactParams,
    ArtifactTextResult,
    "A bounded data-only text preview.",
)
ARTIFACT_PUBLISH = MethodContract(
    "artifact.publish",
    ArtifactPublishParams,
    ArtifactGetResult,
    "Publish a retained task file.",
)
ARTIFACT_LIST = MethodContract(
    "artifact.list",
    ArtifactListParams,
    ArtifactListResult,
    "Retained results without waking EC2.",
)
ARTIFACT_GET = MethodContract(
    "artifact.get",
    ArtifactParams,
    ArtifactGetResult,
    "Published file metadata.",
)
ARTIFACT_SAVE_TO_DRIVE = MethodContract(
    "artifact.save_to_drive",
    ArtifactChangeParams,
    ArtifactDriveResult,
    "Save a published file to the user's connected Drive or OneDrive; its link.",
)
ARTIFACT_PREVIEW = MethodContract(
    "artifact.preview",
    ArtifactReadParams,
    ArtifactPreviewResult,
    "Retained PDF preview chunk; a Drive file's pages as it is now.",
)
ARTIFACT_SHEETS = MethodContract(
    "artifact.sheets",
    ArtifactParams,
    ArtifactSheetsResult,
    "A published spreadsheet's sheets as their cells show (a Drive file's now), cut to the"
    " preview's grid.",
)
ARTIFACT_READ = MethodContract(
    "artifact.read",
    ArtifactReadParams,
    ArtifactReadResult,
    "A bounded published file chunk; a Drive file's Office file as it is now.",
)
ARTIFACT_DELETE = MethodContract(
    "artifact.delete",
    ArtifactChangeParams,
    ArtifactDeleteResult,
    "Explicitly delete a published result.",
)
SHARE_CREATE = MethodContract(
    "share.create",
    ShareCreateParams,
    ShareCreateResult,
    "Share a file or Canvas with named people, or as a link that ends; its address.",
)
SHARE_LIST = MethodContract(
    "share.list",
    ShareTarget,
    ShareListResult,
    "The shares of a file or Canvas open now, the newest first.",
)
SHARE_REVOKE = MethodContract(
    "share.revoke",
    ShareRevokeParams,
    ShareRevokeResult,
    "Stop a share at once.",
)
CANVAS_GET = MethodContract(
    "canvas.get",
    CanvasParams,
    CanvasGetResult,
    "The Canvas a file card names, at its newest version, with its live sources' values.",
)
CANVAS_REFRESH = MethodContract(
    "canvas.refresh",
    CanvasParams,
    CanvasRefreshResult,
    "Read the Canvas's connector sources with the user's connections, at most every 2 s.",
)
CANVAS_IMAGE = MethodContract(
    "canvas.image",
    CanvasImageParams,
    CanvasImageResult,
    "One picture the Canvas holds, as base64.",
)
DOC_GET = MethodContract(
    "doc.get",
    DocParams,
    DocGetResult,
    "The Doc a file card names, at its newest version.",
)
DOC_SAVE = MethodContract(
    "doc.save",
    DocSaveParams,
    DocSaveResult,
    "Save the user's edit as the Doc's next version; refused if it changed since.",
)

FILE_METHODS = (
    ARTIFACT_TEXT,
    ARTIFACT_PUBLISH,
    ARTIFACT_LIST,
    ARTIFACT_GET,
    ARTIFACT_SAVE_TO_DRIVE,
    ARTIFACT_PREVIEW,
    ARTIFACT_SHEETS,
    ARTIFACT_READ,
    ARTIFACT_DELETE,
    SHARE_CREATE,
    SHARE_LIST,
    SHARE_REVOKE,
    CANVAS_GET,
    CANVAS_REFRESH,
    CANVAS_IMAGE,
    DOC_GET,
    DOC_SAVE,
)
