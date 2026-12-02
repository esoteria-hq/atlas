"""Settings › Auto-review: the RPC descriptors that list and remove the apps on the user's Mac
they always allow Atlas to use."""

from atlas.api.contracts.mac_app_grants import (
    MacAppGrantsListParams,
    MacAppGrantsRemoveParams,
    MacAppGrantsResult,
)
from atlas.api.contracts.registry_types import MethodContract

MAC_APP_GRANTS_LIST = MethodContract(
    "mac_app_grants.list",
    MacAppGrantsListParams,
    MacAppGrantsResult,
    "The apps on the user's Mac they pressed Always allow for, by name: Atlas uses each"
    " without asking.",
)
MAC_APP_GRANTS_REMOVE = MethodContract(
    "mac_app_grants.remove",
    MacAppGrantsRemoveParams,
    MacAppGrantsResult,
    "Remove one app's Always allow: Atlas asks again the next time a request uses it. The"
    " apps left. An app not always allowed is refused (invalid params).",
)

MAC_APP_GRANT_METHODS = (
    MAC_APP_GRANTS_LIST,
    MAC_APP_GRANTS_REMOVE,
)
