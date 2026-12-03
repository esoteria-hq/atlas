"""The user's connections over /ws: their apps and keys, GitHub's repositories, the sources Atlas
watches, the AI model's health and whether Atlas's Chrome can start."""

from atlas.api.contracts.browser_health import BrowserHealthParams, BrowserHealthResult
from atlas.api.contracts.connections import (
    ConnectionAddKeyParams,
    ConnectionAddKeyResult,
    ConnectionInviteParams,
    ConnectionInviteResult,
    ConnectionListParams,
    ConnectionListResult,
    ConnectionRemoveParams,
    ConnectionRemoveResult,
    ConnectionStartParams,
    ConnectionStartResult,
    ConnectionUpdateParams,
    ConnectionUpdateResult,
)
from atlas.api.contracts.connectors import ConnectorListParams, ConnectorListResult
from atlas.api.contracts.github import (
    GitHubConnectionParams,
    GitHubRepositoriesResult,
    GitHubSelectParams,
    GitHubSelectResult,
)
from atlas.api.contracts.model_health import ModelHealthParams, ModelHealthResult
from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.sources import SourceListParams, SourceListResult

GITHUB_REPOSITORIES = MethodContract(
    "github.repositories",
    GitHubConnectionParams,
    GitHubRepositoriesResult,
    "List available and selected GitHub repositories.",
)
GITHUB_SELECT = MethodContract(
    "github.select",
    GitHubSelectParams,
    GitHubSelectResult,
    "Select GitHub repository access explicitly.",
)
CONNECTION_START = MethodContract(
    "connection.start",
    ConnectionStartParams,
    ConnectionStartResult,
    "Start connecting one of the user's accounts: the provider's consent page, asking for every"
    " product, to open in the user's browser. The link works once, for 10 minutes. Refused"
    " (invalid params) when this server has no OAuth client for the provider.",
)
CONNECTION_INVITE = MethodContract(
    "connection.invite",
    ConnectionInviteParams,
    ConnectionInviteResult,
    "An admin link for a connector only an admin may connect (`admin_invite`): the user sends"
    " it to their finance admin, whose browser it takes to a fresh sign-in for this profile."
    " It works for seven days, until a sign-in from it connects; the connection then records"
    " who signed in. Refused (invalid params) for any other connector, or one this server"
    " can't sign in to or the profile switched off.",
)
CONNECTION_ADD_KEY = MethodContract(
    "connection.add_key",
    ConnectionAddKeyParams,
    ConnectionAddKeyResult,
    "Connect a key connector (Instantly) with the key the user pasted and the settings asked"
    " beside it: Atlas tests the key with one read and keeps it, as the connection's secret,"
    " only when it works. Answers the connection with Atlas's guesses at the settings asked"
    " once the key is good, or refused words with nothing stored.",
)
CONNECTION_UPDATE = MethodContract(
    "connection.update",
    ConnectionUpdateParams,
    ConnectionUpdateResult,
    "Change a connection's settings, the answers given when connecting it; those left out"
    " keep theirs. An unknown id, a setting its connector doesn't ask or an answer it can't"
    " take is refused (invalid params).",
)
CONNECTION_LIST = MethodContract(
    "connection.list",
    ConnectionListParams,
    ConnectionListResult,
    "The user's connections, in the order they were first made, and the providers this"
    " server can connect. A sign-in finished in the browser shows up here.",
)
CONNECTOR_LIST = MethodContract(
    "connector.list",
    ConnectorListParams,
    ConnectorListResult,
    "Every connector this Atlas knows, in the order the Connectors page lists them: its shelf,"
    " how it connects, whether this server offers it (one whose client ID or secret isn't in"
    " the key file is listed, never connectable), and the user's connections to it.",
)
CONNECTION_REMOVE = MethodContract(
    "connection.remove",
    ConnectionRemoveParams,
    ConnectionRemoveResult,
    "Remove a connection: Atlas is signed out at the provider where it can be, and its tokens"
    " are deleted. An unknown id is refused (invalid params).",
)
MODEL_HEALTH = MethodContract(
    "model.health",
    ModelHealthParams,
    ModelHealthResult,
    "Why Atlas's AI model can't be called for anyone right now (its key missing or refused, its"
    " account out of credit), and since when; null while it works. Only a raised problem is"
    " reported: at once when a run the user started met it, else once a model call failed a"
    " minute or more after it was first met. Work waits for it meanwhile and goes on by itself"
    " once it works.",
)
BROWSER_HEALTH = MethodContract(
    "browser.health",
    BrowserHealthParams,
    BrowserHealthResult,
    "Why a Self-hosted Atlas can't browse on this computer: its own Chrome couldn't start at"
    " install, or refused a page because Chrome couldn't start, with what fixes it; null while"
    " nothing says so, once it opens a page again or its install sets it up again, and wherever a"
    " cloud computer browses.",
)
SOURCE_LIST = MethodContract(
    "source.list",
    SourceListParams,
    SourceListResult,
    "Observation capability and current health for connected sources.",
)

CONNECTION_METHODS = (
    GITHUB_REPOSITORIES,
    GITHUB_SELECT,
    CONNECTION_START,
    CONNECTION_INVITE,
    CONNECTION_ADD_KEY,
    CONNECTION_UPDATE,
    CONNECTION_LIST,
    CONNECTOR_LIST,
    CONNECTION_REMOVE,
    MODEL_HEALTH,
    BROWSER_HEALTH,
    SOURCE_LIST,
)
