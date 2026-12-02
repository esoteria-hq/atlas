"""Settings › Auto-review › Texts: the RPC descriptors that read how texts go, switch Send texts
without asking, and remove an allowed recipient."""

from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.text_sends import (
    TextSends,
    TextSendsReadParams,
    TextSendsRemoveParams,
    TextSendsWithoutAskingParams,
)

TEXT_SENDS_READ = MethodContract(
    "text_sends.read",
    TextSendsReadParams,
    TextSends,
    "Whether Text anyone without asking is on, and the allowed recipients by name: Atlas"
    " texts each without a card once Auto Review checks it.",
)
TEXT_SENDS_WITHOUT_ASKING = MethodContract(
    "text_sends.without_asking",
    TextSendsWithoutAskingParams,
    TextSends,
    "Turn Text anyone without asking on or off: on, every text to one person with no files goes"
    " without a card once Auto Review checks it. How texts go now.",
)
TEXT_SENDS_REMOVE_RECIPIENT = MethodContract(
    "text_sends.remove_recipient",
    TextSendsRemoveParams,
    TextSends,
    "Remove one allowed recipient: Atlas's texts to them wait on their card again. How texts"
    " go now. A person not allowed is refused (invalid params).",
)

TEXT_SEND_METHODS = (
    TEXT_SENDS_READ,
    TEXT_SENDS_WITHOUT_ASKING,
    TEXT_SENDS_REMOVE_RECIPIENT,
)
