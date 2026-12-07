"""The user's own RPC descriptors: the user as Account shows them, their business address, and
Privacy's export and forget."""

from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.rep import (
    BusinessAddress,
    RepBusinessAddress,
    RepBusinessAddressParams,
    RepClockParams,
    RepClockResult,
    RepExportParams,
    RepExportResult,
    RepForgetDeviceParams,
    RepForgetDeviceResult,
    RepForgetParams,
    RepForgetResult,
    RepGetParams,
    RepRenameParams,
    RepRenameResult,
    RepSaveBusinessAddressParams,
    RepView,
)

REP_GET = MethodContract(
    "rep.get",  # allow-word: rep
    RepGetParams,
    RepView,
    "The user's name, mailbox, time zone and the computers signed in to their Atlas.",
)
REP_RENAME = MethodContract(
    "rep.rename",  # allow-word: rep
    RepRenameParams,
    RepRenameResult,
    "Save the name Atlas calls the user by.",
)
REP_BUSINESS_ADDRESS = MethodContract(
    "rep.business_address",  # allow-word: rep
    RepBusinessAddressParams,
    RepBusinessAddress,
    "The user's company and business postal address, which end every email of a campaign"
    " Atlas runs; null until saved.",
)
REP_SAVE_BUSINESS_ADDRESS = MethodContract(
    "rep.save_business_address",  # allow-word: rep
    RepSaveBusinessAddressParams,
    BusinessAddress,
    "Save the user's company and business postal address, as Atlas keeps them.",
)
REP_FORGET_DEVICE = MethodContract(
    "rep.forget_device",  # allow-word: rep
    RepForgetDeviceParams,
    RepForgetDeviceResult,
    "A computer signed out: stop listing it.",
)
REP_CLOCK = MethodContract(
    "rep.clock",  # allow-word: rep
    RepClockParams,
    RepClockResult,
    "The zone the website's browser clock is in; the user's time zone moves to it when that"
    " browser's own zone changed, as a computer's does on the device line. The website's"
    " alone (the gateway names its Device): refused elsewhere, and for a zone Atlas doesn't"
    " know.",
)
REP_EXPORT = MethodContract(
    "rep.export",  # allow-word: rep
    RepExportParams,
    RepExportResult,
    "Every session the user had with Atlas (chats and Compose) and its memory of them.",
)
REP_FORGET = MethodContract(
    "rep.forget",  # allow-word: rep
    RepForgetParams,
    RepForgetResult,
    "Forget for good every session rep.export holds,"  # allow-word: rep
    " and Atlas's memory of the user. Their"
    " mail, calendar, files, meetings, Rolodex and connections stay.",
)

REP_METHODS = (
    REP_GET,
    REP_RENAME,
    REP_BUSINESS_ADDRESS,
    REP_SAVE_BUSINESS_ADDRESS,
    REP_FORGET_DEVICE,
    REP_CLOCK,
    REP_EXPORT,
    REP_FORGET,
)
