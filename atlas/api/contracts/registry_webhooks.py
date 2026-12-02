"""Custom webhook setup and delivery-history RPC contracts."""

from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.webhooks import (
    WebhookChangeParams,
    WebhookCreateParams,
    WebhookHistoryResult,
    WebhookListParams,
    WebhookListResult,
    WebhookParams,
    WebhookSetupResult,
)

WEBHOOK_LIST = MethodContract(
    "webhook.list",
    WebhookListParams,
    WebhookListResult,
    "Read declared webhook fields and verified state without secrets.",
)
WEBHOOK_CREATE = MethodContract(
    "webhook.create",
    WebhookCreateParams,
    WebhookSetupResult,
    "Configure a protected webhook and return its secret once.",
)
WEBHOOK_ROTATE = MethodContract(
    "webhook.rotate",
    WebhookChangeParams,
    WebhookSetupResult,
    "Rotate the private signing proof.",
)
WEBHOOK_HISTORY = MethodContract(
    "webhook.history",
    WebhookParams,
    WebhookHistoryResult,
    "Read non-secret verified delivery history.",
)

WEBHOOK_METHODS = (
    WEBHOOK_LIST,
    WEBHOOK_CREATE,
    WEBHOOK_ROTATE,
    WEBHOOK_HISTORY,
)
