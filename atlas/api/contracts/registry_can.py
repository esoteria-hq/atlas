"""What Atlas can start in a work area: the RPC descriptors that list an area's starts and pin or
unpin one. A pin or unpin answers the area's starts as they now read."""

from atlas.api.contracts.can import CanListParams, CanListResult, CanPinParams
from atlas.api.contracts.registry_types import MethodContract

CAN_LIST = MethodContract(
    "can.list",
    CanListParams,
    CanListResult,
    "The area's starts, each with when it came to Atlas, when a chat was last started with it and"
    " whether the user pinned it; the pinned first, in the order pinned, then the table's order.",
)
CAN_PIN = MethodContract(
    "can.pin",
    CanPinParams,
    CanListResult,
    "Pin a start on its area's page; one already pinned stays where it is. A fifth pin on an area,"
    " or a start the area doesn't offer, is refused (invalid params) and nothing changes.",
)
CAN_UNPIN = MethodContract(
    "can.unpin",
    CanPinParams,
    CanListResult,
    "Unpin a start from its area's page; one not pinned changes nothing.",
)

CAN_METHODS = (CAN_LIST, CAN_PIN, CAN_UNPIN)
