"""Settings › Secrets: the RPC descriptors that list, save and delete the user's secrets for the
cloud computer's commands, by name; and the chat's Secret request card's."""

from atlas.api.contracts.cloud_secrets import (
    SavedSecret,
    SecretDeleteParams,
    SecretDeleteResult,
    SecretListParams,
    SecretListResult,
    SecretRequestListParams,
    SecretRequestListResult,
    SecretRequestParams,
    SecretRequestResult,
    SecretRequestSubmitParams,
    SecretSaveParams,
)
from atlas.api.contracts.registry_types import MethodContract

SECRET_LIST = MethodContract(
    "secret.list",
    SecretListParams,
    SecretListResult,
    "The names of the user's secrets for the cloud computer's commands, never their values.",
)
SECRET_SAVE = MethodContract(
    "secret.save",
    SecretSaveParams,
    SavedSecret,
    "Save a secret the user typed for the cloud computer's commands, replacing its namesake.",
)
SECRET_DELETE = MethodContract(
    "secret.delete",
    SecretDeleteParams,
    SecretDeleteResult,
    "Delete a secret: no later command gets it.",
)
SECRET_REQUEST_LIST = MethodContract(
    "secret_request.list",
    SecretRequestListParams,
    SecretRequestListResult,
    "The chat's Secret request cards, oldest first, each under the reply whose request_secret"
    " step asked: waiting, saved, declined or ended. Never a value.",
)
SECRET_REQUEST_SUBMIT = MethodContract(
    "secret_request.submit",
    SecretRequestSubmitParams,
    SecretRequestResult,
    "The secret the user pasted into a waiting card: saved for every later command and the"
    " chat carried on, told only its name. Never answered back or logged. Refused (invalid"
    " params) for a card no longer waiting or a name or size the cloud computer refuses.",
)
SECRET_REQUEST_DISMISS = MethodContract(
    "secret_request.dismiss",
    SecretRequestParams,
    SecretRequestResult,
    "The user's Dismiss on a waiting Secret request card: declined, and the chat carries on"
    " without it. Refused (invalid params) for a card no longer waiting.",
)

CLOUD_SECRET_METHODS = (
    SECRET_LIST,
    SECRET_SAVE,
    SECRET_DELETE,
    SECRET_REQUEST_LIST,
    SECRET_REQUEST_SUBMIT,
    SECRET_REQUEST_DISMISS,
)
