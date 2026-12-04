"""Slack: Atlas's OAuth client, signed in as the rep with user scopes only, Slack's own way of
signing in and refreshing, who signed in and in which workspace, signing out, the one path
every Web API call a connection makes goes through (`call`).

Slack's sign-in isn't Google's or Microsoft's: the scopes go in `user_scope` (no bot scopes, so
no bot joins the workspace), there is no PKCE (Atlas is a confidential client, and an app with
PKCE on loses its refresh tokens after 30 days), the code exchange and refresh send the client's
ID and secret by HTTP Basic, and the rep's token comes back under `authed_user`. Token rotation
is on: an access token lasts 12 hours, and each refresh token works once. Every Web API answer
is HTTP 200 with `ok` true or false, so a refused token is an error code (`invalid_auth`), not a
401; `_PROBLEMS` turns each code into a kind of problem with words for the user.

A Self-hosted Atlas, whose http address Slack's sign-in can't return to, signs in through
Esoteria's desktop app where the Mac download carries it: a public client with no secret, its
sign-in returning through Esoteria's https page, sending PKCE's challenge, and its exchange the
client ID and verifier in the form; with token rotation off its token comes back with no refresh
token and never expires. Otherwise, or by the user's choice, it takes the User OAuth Token of the
user's own app made from Atlas's `manifest` (`own_token`): with token rotation off it never
expires, and having no refresh token it is never refreshed. Requests go only
to Slack's Web API, a file's bytes only from Slack's files host (`slack_files`), and a shared
file's bytes only to an upload address on that host (`slack_uploads`;
docs/adr/2026-10-09-slack-through-its-own-api-as-the-rep.md).
"""

import json
import logging
import re
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx

from atlas.integrations.errors import BUSY, ProblemKind, ProviderError, retry_after
from atlas.integrations.json_shapes import json_object
from atlas.integrations.keys import KeyRefused
from atlas.integrations.oauth import Account, OAuthApp, OAuthError, SignedOut, lasting
from atlas.integrations.tokens import Tokens
from atlas.workspace import Workspace

logger = logging.getLogger(__name__)

API = "https://slack.com/api/"

_NOT_ACCEPTED = "Slack no longer accepts Atlas's sign-in."
# What Slack's error codes mean for a call Atlas makes as the rep: the kind of problem and why,
# in plain words, which may name a field of Slack's answer (`{needed}`). A code not here is a
# failure that names it.
_PROBLEMS: dict[str, tuple[ProblemKind, str]] = {
    # The access token is refused; a refreshed one may do.
    "invalid_auth": ("token_refused", _NOT_ACCEPTED),
    "not_authed": ("token_refused", _NOT_ACCEPTED),
    "token_expired": ("token_refused", _NOT_ACCEPTED),
    # The rep's sign-in is gone; only connecting again brings it back.
    "token_revoked": (
        "needs_reconnect",
        "You were signed out of this Slack workspace, or its admin removed Atlas.",
    ),
    "account_inactive": (
        "needs_reconnect",
        "Your account in this Slack workspace was deactivated.",
    ),
    "team_access_not_granted": (
        "needs_reconnect",
        "This Slack workspace's admin hasn't given Atlas access to it.",
    ),
    "org_login_required": (
        "needs_reconnect",
        "Slack wants you to sign in to this workspace again.",
    ),
    # Slack is busy: tried again after as long as it asks (`Retry-After`).
    "ratelimited": ("rate_limited", "Slack says Atlas is asking too often."),
    # The rep may not do this, or Atlas's sign-in doesn't allow it (Slack names the scope it
    # lacks in `needed`).
    "missing_scope": (
        "not_allowed",
        "Atlas's sign-in to this Slack workspace doesn't allow {needed}. Ask the user to connect"
        " the workspace again: Connect Slack on the Connectors page.",
    ),
    "not_in_channel": (
        "not_allowed",
        "The user isn't in that Slack channel, so Atlas can't read it.",
    ),
    "restricted_action": ("not_allowed", "This Slack workspace's admin doesn't allow that."),
    "is_archived": ("not_allowed", "That Slack channel is archived."),
    # What was asked for isn't there, or the rep can't see it.
    "channel_not_found": (
        "not_found",
        "Slack has no such channel, or it is private and the user isn't in it.",
    ),
    "user_not_found": ("not_found", "Slack has nobody by that member id in this workspace."),
    "users_not_found": ("not_found", "Slack has nobody with that email in this workspace."),
    "message_not_found": ("not_found", "Slack has no such message."),
    "thread_not_found": ("not_found", "Slack has no such thread."),
    "file_not_found": ("not_found", "Slack has no such file, or the user can't see it."),
    "file_deleted": ("not_found", "That Slack file was deleted."),
    # A message Slack won't post.
    "msg_too_long": ("failed", "The message is too long for Slack."),
    "no_text": ("failed", "The message has no words."),
    "restricted_action_read_only_channel": (
        "not_allowed",
        "Only some people may post in that Slack channel, and the user isn't one of them.",
    ),
    "restricted_action_thread_only_channel": (
        "not_allowed",
        "That Slack channel takes replies in threads only.",
    ),
    "restricted_action_non_threadable_channel": (
        "not_allowed",
        "That Slack channel doesn't take replies in threads.",
    ),
    "cannot_reply_to_message": ("not_allowed", "Slack doesn't take replies to that message."),
    # A message Slack won't change or remove, a reaction or status it won't set.
    "cant_update_message": ("not_allowed", "Slack lets the user change only their own messages."),
    "cant_delete_message": ("not_allowed", "Slack lets the user delete only their own messages."),
    "edit_window_closed": (
        "not_allowed",
        "This Slack workspace no longer lets that message be edited: its admin limits how long"
        " after posting a message can change.",
    ),
    "invalid_name": ("failed", "Slack has no emoji by that name."),
    "too_many_emoji": ("failed", "That message has as many different emoji as Slack allows."),
    "too_many_reactions": ("failed", "The user has as many reactions there as Slack allows."),
    "profile_set_failed": ("failed", "Slack didn't save the status."),
    "too_long": ("failed", "The status is longer than Slack allows (100 characters)."),
    "message_limit_exceeded": (
        "failed",
        "This Slack workspace has used up the messages its free plan allows for now.",
    ),
    # A file Slack won't take for sharing.
    "file_uploads_disabled": (
        "not_allowed",
        "This Slack workspace's admin has turned off sharing files.",
    ),
    "file_uploads_except_images_disabled": (
        "not_allowed",
        "This Slack workspace's admin allows sharing only images.",
    ),
    "file_type_not_allowed": (
        "not_allowed",
        "This Slack workspace doesn't allow that kind of file.",
    ),
    "file_upload_size_restricted": (
        "not_allowed",
        "This Slack workspace doesn't allow files that large.",
    ),
    "storage_limit_reached": (
        "failed",
        "This Slack workspace has used up the file storage its plan allows.",
    ),
    "user_is_external_guest": (
        "not_allowed",
        "The user is a guest from another company in this Slack workspace, and guests can't share"
        " files there.",
    ),
}
# Codes whose words differ for one method: posting in a channel the rep isn't in (a message, or
# files shared with words), not reading it.
_NOT_IN_CHANNEL: tuple[ProblemKind, str] = (
    "not_allowed",
    "The user isn't in that Slack channel, so Atlas can't post in it.",
)
_PROBLEMS_OF: dict[str, dict[str, tuple[ProblemKind, str]]] = {
    "chat.postMessage": {"not_in_channel": _NOT_IN_CHANNEL},
    "files.completeUploadExternal": {"not_in_channel": _NOT_IN_CHANNEL},
}
# The methods Slack limits to one call a minute for an app it hasn't listed: reading a
# conversation. Waiting on one of them is Slack's limit, not Slack being busy.
_READ_LIMITED = frozenset({"conversations.history", "conversations.replies"})
_READ_LIMIT = "it limits how often Atlas may read"
# The refusals of a refresh that mean the rep's sign-in is gone.
_SIGNED_OUT = frozenset(
    {"invalid_refresh_token"}
    | {code for code, (kind, _) in _PROBLEMS.items() if kind == "needs_reconnect"}
)
# A Web API method's name, such as auth.test or users.info: never a path or another host.
_METHOD = re.compile(r"[a-z]+(\.[a-zA-Z]+)+")

# Everything Atlas will ever ask of a rep's Slack, asked for at once: reading and searching what
# the rep can see, finding people and channels, files, sending as the rep (in a DM or a new
# group DM too: im:write, mpim:write; chat:write also edits and deletes their own messages),
# reacting, and setting their status. The history scopes are also what Slack's message events
# need, so reps won't sign in again for proactivity. A workspace connected before reactions:write
# and users.profile:write were asked for is refused those two (`missing_scope`) until the rep
# connects it again.
SLACK_SCOPES: tuple[str, ...] = (
    "channels:history",
    "groups:history",
    "im:history",
    "mpim:history",
    "channels:read",
    "groups:read",
    "im:read",
    "mpim:read",
    "users:read",
    "users:read.email",
    "search:read",
    "files:read",
    "files:write",
    "chat:write",
    "im:write",
    "mpim:write",
    "reactions:write",
    "users.profile:write",
)


def slack_app(client_id: str, client_secret: str) -> OAuthApp:
    return OAuthApp(
        provider="slack",
        name="Slack",
        client_id=client_id,
        client_secret=client_secret,
        authorize_url="https://slack.com/oauth/v2/authorize",
        token_url=f"{API}oauth.v2.access",
        scopes=SLACK_SCOPES,
    )


def consent_url(app: OAuthApp, *, redirect_uri: str, state: str, challenge: str) -> str:
    """Slack's page, where the user picks a workspace and allows Atlas's user scopes. Only a
    public client (`_public`) sends PKCE's `challenge`."""
    query = {
        "client_id": app.client_id,
        "user_scope": ",".join(app.scopes),
        "redirect_uri": redirect_uri,
        "state": state,
    }
    if _public(app):
        query |= {"code_challenge": challenge, "code_challenge_method": "S256"}
    return f"{app.authorize_url}?{urlencode(query)}"


async def exchange_code(
    app: OAuthApp,
    http: httpx.AsyncClient,
    *,
    code: str,
    verifier: str,
    redirect_uri: str,
    now: float,
) -> Tokens:
    """The user's tokens for the code Slack's page gave, `now` being Unix seconds; a public
    client sends PKCE's `verifier`. With token rotation on, the access token lasts 12 hours and
    comes with a refresh token; an answer without one is refused, but a public client's, whose
    token then never expires. Raises OAuthError."""
    form, auth = _client(app)
    if _public(app):
        form["code_verifier"] = verifier
    response = await http.post(
        app.token_url,
        data={**form, "code": code, "redirect_uri": redirect_uri},
        auth=auth,
    )
    user = json_object(_answer(response).get("authed_user"))
    return _tokens(user, now=now, rotates=not _public(app))


async def refresh(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float) -> Tokens:
    """Fresh tokens for `tokens`, `now` being Unix seconds: an access token for another 12 hours
    and a new refresh token, which replaces the old one, since each works once. Slack answers
    them flat; under `authed_user` is read too. Raises SignedOut when Slack refuses the refresh
    token or has signed the rep out, OAuthError for any other refusal."""
    if not tokens.refresh_token or not app.client_id:
        # The user's own app's token (`own_token`), or one Esoteria's app gave on an Atlas set up
        # for the user's own app: only a new token replaces it.
        raise SignedOut("no_refresh_token")
    form, auth = _client(app)
    response = await http.post(
        app.token_url,
        data={**form, "grant_type": "refresh_token", "refresh_token": tokens.refresh_token},
        auth=auth,
    )
    try:
        answer = _answer(response)
    except OAuthError as refused:
        if refused.error in _SIGNED_OUT:
            raise SignedOut(refused.error) from refused
        raise
    return _tokens({**answer, **json_object(answer.get("authed_user"))}, now=now, before=tokens)


def _public(app: OAuthApp) -> bool:
    """A public client, with no secret and PKCE on: Esoteria's desktop app."""
    return not app.client_secret


def _client(app: OAuthApp) -> tuple[dict[str, str], httpx.Auth]:
    """How a request to `oauth.v2.access` names the client: by its ID and secret by HTTP Basic,
    or a public client by its ID in the form alone, with no authentication (`httpx.Auth()`)."""
    if _public(app):
        return {"client_id": app.client_id}, httpx.Auth()
    return {}, httpx.BasicAuth(app.client_id, app.client_secret)


def _tokens(
    user: dict[str, Any], *, now: float, before: Tokens | None = None, rotates: bool = True
) -> Tokens:
    """The user's tokens in Slack's answer; scopes it leaves out are those `before` had. An
    answer with no refresh token is refused where Slack doesn't rotate the token (rotation off)."""
    access, refresh = user.get("access_token"), user.get("refresh_token", None if rotates else "")
    if not isinstance(access, str) or not isinstance(refresh, str):
        raise OAuthError("no_refresh_token", "Slack sent no user token that can be refreshed.")
    granted = tuple(scope for scope in str(user.get("scope", "")).split(",") if scope)
    return Tokens(
        access_token=access,
        refresh_token=refresh,
        expires_at=lasting(user.get("expires_in"), now=now),
        scopes=granted or (before.scopes if before else ()),
    )


async def account(http: httpx.AsyncClient, tokens: Tokens) -> Account:
    """Who signed in and where: the workspace and member (`auth.test`), then the member's email
    and name (`users.info`). Raises OAuthError."""
    access_token = tokens.access_token
    signed_in = await _call(http, access_token, "auth.test")
    member = str(signed_in.get("user_id", ""))
    user = json_object((await _call(http, access_token, "users.info", user=member)).get("user"))
    profile = json_object(user.get("profile"))
    email = str(profile.get("email") or "")
    if not email:
        raise OAuthError("no_email", "Slack didn't say the user's email.")
    name = profile.get("display_name") or profile.get("real_name") or user.get("real_name") or ""
    workspace = Workspace(
        id=str(signed_in.get("team_id", "")),
        name=str(signed_in.get("team", "")),
        address=urlsplit(str(signed_in.get("url", ""))).hostname or "",
    )
    return Account(email.lower(), str(name), workspace=workspace, member=member)


def manifest() -> str:
    """The manifest the user makes their own Slack app from on a Self-hosted Atlas, whose
    sign-in Slack can't return to (http, not https): Atlas's user scopes and no bot, so it acts
    as the user alone, as Esoteria's app does; token rotation off, so the User OAuth Token it
    shows once installed never expires (docs.slack.dev, App manifest reference)."""
    return json.dumps(
        {
            "display_information": {
                "name": "Atlas",
                "description": "Atlas reads and sends Slack messages as you.",
            },
            "oauth_config": {"scopes": {"user": list(SLACK_SCOPES)}},
            "settings": {"token_rotation_enabled": False},
        },
        indent=2,
    )


# Why Slack refused a pasted token, in the user's words; any other code is named.
_TOKEN_REFUSED = {
    "invalid_auth": "Slack doesn't accept that token. Copy the User OAuth Token again from your"
    " app's OAuth & Permissions page.",
    "not_authed": "Paste the User OAuth Token from your app's OAuth & Permissions page.",
    "token_revoked": "That token was revoked. Install your app again and copy its new User OAuth"
    " Token.",
    "token_expired": "That token has expired: your app has token rotation on. Make the app from"
    " Atlas's manifest, which turns it off.",
    "account_inactive": "Your account in that Slack workspace was deactivated.",
    "missing_scope": "That token doesn't allow {needed}. Make the app from Atlas's manifest, then"
    " install it again and copy the new token.",
    "no_email": "That token doesn't allow users:read.email. Make the app from Atlas's manifest,"
    " then install it again and copy the new token.",
}


async def own_token(http: httpx.AsyncClient, token: str) -> tuple[Account, Tokens]:
    """Whose the User OAuth Token the user's own app showed is (`account`), and the tokens to
    keep: no refresh token and no expiry, with Atlas's scopes, which its manifest asks for.
    Raises KeyRefused in the user's words, httpx errors when Slack can't be reached."""
    tokens = Tokens(access_token=token, refresh_token="", expires_at=None, scopes=SLACK_SCOPES)
    try:
        return await account(http, tokens), tokens
    except OAuthError as refused:
        needed = refused.answer.get("needed") if isinstance(refused, _Refused) else None
        words = _TOKEN_REFUSED.get(refused.error, f"Slack refused that token ({refused.error}).")
        raise KeyRefused(words.format(needed=needed or "what Atlas needs")) from refused


async def revoke(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens) -> None:
    """Sign Atlas out of the workspace: Slack's `auth.revoke`, with the rep's access token.
    Raises OAuthError when Slack refuses it (`token_expired` once its 12 hours are up), httpx
    errors when Slack can't be reached."""
    await _call(http, tokens.access_token, "auth.revoke")


def products(scopes: tuple[str, ...]) -> list[str]:
    """None: Slack's page has nothing to tick, so the rep allows all of Atlas's scopes or none."""
    return []


async def call(
    http: httpx.AsyncClient, access_token: str, method: str, **params: str
) -> dict[str, Any]:
    """Slack's Web API `method` as the rep, for a connection's `call`: its answer. Every Web API
    call a connection makes goes through here. Raises ProviderError: `token_refused` (a refreshed
    token may do), `needs_reconnect` (the rep's sign-in is gone), `rate_limited` (with how long
    Slack asked Atlas to wait), `not_allowed`, `not_found`, `failed` (with the HTTP status, so a
    5xx reads as maybe done), carrying Slack's error code as `said`; httpx errors when Slack
    doesn't answer. A warning in an answer Slack gave is logged, never passed on."""
    try:
        answer = await _call(http, access_token, method, **params)
    except _Refused as refused:
        failed = ("failed", f"Slack answered with an error ({refused.error}).")
        problems = {**_PROBLEMS, **_PROBLEMS_OF.get(method, {})}
        kind, why = problems.get(refused.error, failed)
        words = why.format(needed=refused.answer.get("needed") or "this")
        reason = _READ_LIMIT if method in _READ_LIMITED else BUSY
        raise ProviderError(
            kind,
            words,
            retry_after=refused.retry_after,
            wait_reason=reason,
            status=refused.status,
            said=refused.error,
        ) from refused
    if warning := answer.get("warning"):
        logger.warning("Slack warned about %s: %s", method, warning)
    return answer


async def _call(
    http: httpx.AsyncClient, access_token: str, method: str, **params: str
) -> dict[str, Any]:
    """Slack's Web API `method` as the rep; its answer. Raises OAuthError."""
    if not _METHOD.fullmatch(method):
        raise ValueError(f"not a Slack Web API method: {method!r}")
    response = await http.post(
        f"{API}{method}", data=params, headers={"Authorization": f"Bearer {access_token}"}
    )
    return _answer(response)


class _Refused(OAuthError):
    """Slack's `ok: false`: its error code, the rest of its answer, and how long it asked Atlas
    to wait when it is busy."""

    def __init__(
        self,
        error: str,
        answer: dict[str, Any],
        *,
        retry_after: float | None = None,
        status: int | None = None,
    ) -> None:
        super().__init__(error)
        self.answer = answer
        self.retry_after = retry_after
        # The HTTP status when Slack failed on its own side (a 5xx), which may have done it.
        self.status = status


def _answer(response: httpx.Response) -> dict[str, Any]:
    """Slack's answer; raises _Refused with Slack's error code when it says `ok: false`."""
    if response.status_code == 429:
        raise _Refused("ratelimited", {}, retry_after=retry_after(response))
    try:
        body: object = response.json()
    except ValueError:
        body = None
    answer = json_object(body)
    if response.is_error or answer.get("ok") is not True:
        raise _Refused(
            str(answer.get("error") or response.status_code), answer, status=response.status_code
        )
    return answer
