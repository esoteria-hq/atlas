"""Signing in to an MCP server the MCP way, for a provider that takes no client of Esoteria's
(Apollo, and each app of the apps table that signs in through its MCP server, or through its API
where the vendor's authorization server registers clients the same way: Tomba's): the server's
protected-resource metadata names its authorization server, whose metadata names its endpoints;
the profile registers itself there as a public client (dynamic client registration: no secret,
PKCE S256) with the sign-in's return address (keeping the secret a server gives it anyway,
Day.ai's, and sending it with every token and revocation request, as `client_secret_post`), or,
where the server registers no clients but reads a client's description (a client ID metadata
document: Affinity's), is known there by the address of Esoteria's client description naming that
return address (`atlas.client_description`, served by the gateway), or, where it does neither
(Asana's), signs in as the client Esoteria registered with the vendor, its id and secret from the
key file (the secret never kept in the profile), and keeps which in its credentials folder for
every later sign-in.
Esoteria's client is used wherever the app's entry names one; otherwise registration wins wherever
the server offers it, so a server that takes both (TheirStack's) is registered with. The consent
page and every token request name the MCP server as their `resource`: the resource its metadata
names when that is the server's address or a part of it (Hunter names its host), as the MCP SDKs
ask, else the server's address; an app's API names one only where its metadata does (Tomba's names
none, so none is asked). The authorization server's metadata must name the issuer it was asked of
(an empty path the same as `/`, as RFC 3986 has it: Dropcontact's names its host with a closing
slash), or the one the provider says it names instead (Prospeo's). A server that gives no refresh
token (Anymail Finder's) is registered for codes alone, and its sign-in lasts until its access runs
out or is refused: then the rep reconnects.

A registration is kept for each return address the profile has signed in from (the gateway's,
or the engine's own in development), and each connection's tokens name the client they were
issued to, so a new return address never breaks an older connection's refresh. A server at the
rep's own address (n8n's) is registered with for that address alone: two reps' instances, or
one rep's two, never share a client.
"""

import re
from dataclasses import dataclass, replace
from typing import Any, cast
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from atlas import client_description, paths
from atlas.credential_values import remember
from atlas.integrations.json_shapes import json_object
from atlas.integrations.oauth import OAuthError, SignedOut, lasting
from atlas.integrations.tokens import CredentialsShut, Tokens, read_private, write_private

# The refusals of a refresh that mean the rep's sign-in, or the profile's registration, is gone.
_SIGNED_OUT = frozenset({"invalid_grant", "invalid_client", "unauthorized_client"})
_ENDPOINTS = ("authorization_endpoint", "token_endpoint")


@dataclass(frozen=True)
class McpServer:
    """One provider's MCP server and what Atlas asks of its sign-in."""

    provider: str
    # As the rep knows it, for messages: "Apollo".
    name: str
    # The MCP server's address, which every token is asked for unless its metadata names a part.
    resource: str
    # The authorization server, when the resource's metadata names none.
    issuer: str
    # The scopes asked for at registration and sign-in; none asks for none, and the server
    # grants what it assigns.
    scopes: tuple[str, ...]
    # The issuer its authorization server's metadata names when that isn't the server asked
    # (Prospeo's); None when they must agree, as RFC 8414 asks.
    issuer_named: str | None = None
    # Whether a sign-in gives a refresh token; without one, it lasts as long as its access.
    refreshes: bool = True
    refresh_optional: bool = False
    resource_metadata_url: str | None = None
    # The address the rep gave, for a server at the rep's own address (n8n's), whose registration
    # is kept for it alone; None for a server of the provider's own.
    at: str | None = None
    # Whether every sign-in request names `resource` where its protected-resource metadata names
    # none: an MCP server's address always does; an app's API (Tomba's) names none then.
    resource_by_default: bool = True
    # The client Esoteria registered with the vendor, its id and secret from the key file, where
    # the server registers none and reads no descriptions (Asana's); None where each profile
    # registers itself.
    client: tuple[str, str] | None = None
    # What its consent page is asked beyond OAuth's own (Dropbox's `token_access_type=offline`).
    consent_asks: tuple[tuple[str, str], ...] = ()
    # Whether its revocation endpoint takes the access token as its bearer and no form (Dropbox's)
    # rather than RFC 7009's form.
    revokes_by_bearer: bool = False

    def __post_init__(self) -> None:
        if self.client is not None:
            remember(self.client[1])


@dataclass(frozen=True)
class _Registration:
    """What the profile keeps of its registration: the authorization server's endpoints, and
    its client for each return address."""

    authorization_endpoint: str
    token_endpoint: str
    revocation_endpoint: str | None
    clients: dict[str, str]
    # The resource every consent and token request names; None where they name none.
    resource: str | None
    # The secret the server gave each client id where it gave one, though Atlas asked for none.
    secrets: dict[str, str]
    scopes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for value in self.secrets.values():
            remember(value)


async def consent_url(
    server: McpServer, http: httpx.AsyncClient, *, redirect_uri: str, state: str, challenge: str
) -> str:
    """The server's consent page for the profile's client at `redirect_uri`, registering one
    first when the profile has none for that return address (or, where the server registers no
    clients but reads descriptions, naming Esoteria's client description for it). Raises
    OAuthError when the server refuses, its metadata won't do, or it takes only a description and
    no description names `redirect_uri` (an engine reached without the gateway), httpx errors when
    it can't be reached."""
    registration = _load(server)
    kept = registration.clients.get(redirect_uri) if registration else None
    # Esoteria's client, where the vendor knows Atlas only by it, is asked for again once the key
    # file names another.
    changed_apollo = (
        server.provider == "apollo"
        and registration is not None
        and set(server.scopes) != set(registration.scopes)
    )
    if (
        registration is None
        or kept is None
        or changed_apollo
        or (server.client and kept != server.client[0])
    ):
        registration = await _register(server, http, redirect_uri, registration)
    query = {
        "client_id": registration.clients[redirect_uri],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        **_naming(registration.resource),
        **dict(server.consent_asks),
    }
    if server.scopes:
        query["scope"] = " ".join(server.scopes)
    # An authorize address may carry a query of its own (Ramp's `?auth_level=auto`): kept first.
    page = urlsplit(registration.authorization_endpoint)
    merged = [*parse_qsl(page.query, keep_blank_values=True), *query.items()]
    return urlunsplit(page._replace(query=urlencode(merged)))


async def exchange_code(
    server: McpServer,
    http: httpx.AsyncClient,
    *,
    code: str,
    verifier: str,
    redirect_uri: str,
    now: float,
) -> Tokens:
    """The tokens the consent page's one-time code stands for, issued to the profile's client at
    `redirect_uri`; `now` is Unix seconds. Raises OAuthError."""
    registration = _load(server)
    client_id = registration.clients.get(redirect_uri) if registration else None
    if registration is None or client_id is None:
        raise OAuthError("not_registered", f"Atlas isn't registered with {server.name} here.")
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
        "code_verifier": verifier,
        **_naming(registration.resource),
        **_secret(server, registration, client_id),
    }
    answer = _answer(await http.post(registration.token_endpoint, data=form))
    return _tokens(
        answer,
        client_id=client_id,
        now=now,
        refreshes=server.refreshes and not server.refresh_optional,
    )


async def refresh(
    server: McpServer, http: httpx.AsyncClient, tokens: Tokens, *, now: float
) -> Tokens:
    """Fresh tokens for `tokens`, from the client they were issued to; a new refresh token
    replaces the old one, and scopes left out are kept. Raises SignedOut when the server refuses
    the refresh token or the profile's client (or the profile no longer has its registration, or
    the sign-in gave no refresh token), OAuthError for any other refusal."""
    registration = _load(server)
    if registration is None:
        raise SignedOut("not_registered")
    if not tokens.refresh_token:
        raise SignedOut("no_refresh_token")
    form = {
        "grant_type": "refresh_token",
        "refresh_token": tokens.refresh_token,
        "client_id": tokens.client_id,
        **_naming(registration.resource),
        **_secret(server, registration, tokens.client_id),
    }
    try:
        answer = _answer(await http.post(registration.token_endpoint, data=form))
    except OAuthError as refused:
        if refused.error in _SIGNED_OUT:
            raise SignedOut(refused.error) from refused
        raise
    return _tokens(answer, client_id=tokens.client_id, now=now, before=tokens)


async def revoke(server: McpServer, http: httpx.AsyncClient, tokens: Tokens) -> None:
    """Sign Atlas out at the server by the refresh token (the access token, for a sign-in that
    gave none, or for a server taking it as bearer, which `tokens` must then hold fresh), where it
    has a revocation endpoint. Raises httpx errors when it can't be reached or refuses."""
    registration = _load(server)
    if registration is None or registration.revocation_endpoint is None:
        return
    if server.revokes_by_bearer:
        bearer = {"Authorization": f"Bearer {tokens.access_token}"}
        response = await http.post(registration.revocation_endpoint, headers=bearer)
        response.raise_for_status()
        return
    form = {
        "token": tokens.refresh_token or tokens.access_token,
        "token_type_hint": "refresh_token" if tokens.refresh_token else "access_token",
        "client_id": tokens.client_id,
        **_secret(server, registration, tokens.client_id),
    }
    response = await http.post(registration.revocation_endpoint, data=form)
    response.raise_for_status()


async def _register(
    server: McpServer,
    http: httpx.AsyncClient,
    redirect_uri: str,
    registration: _Registration | None,
) -> _Registration:
    """Register the profile's client for `redirect_uri`, beside those it has, and keep it: as
    Esoteria's client where the app's entry names one (its secret not kept), else by dynamic
    registration where the server offers it, else by Esoteria's client description where the
    server reads one."""
    resource, issuer = await _protected_resource(server, http)
    metadata = await _metadata(server, http, issuer)
    registration_endpoint = metadata.get("registration_endpoint")
    secrets = dict(registration.secrets) if registration else {}
    if server.client is not None:
        client_id = server.client[0]
    elif _https(registration_endpoint):
        registration_server = (
            replace(server, refreshes=False)
            if server.refresh_optional
            and "refresh_token" not in metadata.get("grant_types_supported", ["refresh_token"])
            else server
        )
        client_id, secret = await _registered(
            registration_server, http, str(registration_endpoint), redirect_uri
        )
        secrets |= {client_id: secret} if secret else {}
    elif metadata.get("client_id_metadata_document_supported") is True:
        client_id = client_description.address_for(redirect_uri)
        if client_id is None:
            raise OAuthError(
                "no_client_description",
                f"{server.name} knows Atlas only from Atlas's server, by its client description.",
            )
    else:
        raise OAuthError("no_registration", f"{server.name} doesn't let Atlas register itself.")
    revocation = metadata.get("revocation_endpoint")
    kept = _Registration(
        authorization_endpoint=metadata["authorization_endpoint"],
        token_endpoint=metadata["token_endpoint"],
        revocation_endpoint=revocation if _https(revocation) else None,
        clients={
            **(
                registration.clients
                if registration
                and not (
                    server.provider == "apollo" and set(registration.scopes) != set(server.scopes)
                )
                else {}
            ),
            redirect_uri: client_id,
        },
        resource=resource,
        secrets=secrets,
        scopes=server.scopes,
    )
    write_private(
        paths.sign_in_registration(server.provider, server.at),
        {
            "authorization_endpoint": kept.authorization_endpoint,
            "token_endpoint": kept.token_endpoint,
            "revocation_endpoint": kept.revocation_endpoint,
            "clients": kept.clients,
            "resource": kept.resource,
            "secrets": kept.secrets,
            "scopes": kept.scopes,
        },
    )
    return kept


async def _registered(
    server: McpServer, http: httpx.AsyncClient, endpoint: str, redirect_uri: str
) -> tuple[str, str | None]:
    """The client id the server's dynamic registration gives a public client returning to
    `redirect_uri`, and the secret it gives that client anyway, if it gives one. Raises
    OAuthError."""
    body: dict[str, Any] = {
        "client_name": "Atlas",
        "redirect_uris": [redirect_uri],
        "grant_types": ["authorization_code", "refresh_token"]
        if server.refreshes
        else ["authorization_code"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }
    if server.scopes:
        body["scope"] = " ".join(server.scopes)
    client = _answer(await http.post(endpoint, json=body))
    client_id = client.get("client_id")
    if not isinstance(client_id, str) or not client_id:
        raise OAuthError("no_client_id", f"{server.name} registered Atlas without a client id.")
    secret = client.get("client_secret")
    remember(secret if isinstance(secret, str) else None)
    return client_id, secret if isinstance(secret, str) and secret else None


async def _metadata(server: McpServer, http: httpx.AsyncClient, issuer: str) -> dict[str, Any]:
    """The authorization server's metadata, its consent and token endpoints https. Raises
    OAuthError."""
    metadata = _answer(await http.get(_well_known(issuer, "oauth-authorization-server")))
    named = metadata.get("issuer")
    if not any(_same_issuer(named, asked) for asked in (issuer, server.issuer_named or issuer)):
        raise OAuthError("wrong_issuer", f"{server.name}'s sign-in server names another issuer.")
    if not all(_https(metadata.get(key)) for key in _ENDPOINTS):
        raise OAuthError("no_endpoints", f"{server.name}'s sign-in server names no endpoints.")
    return metadata


async def _protected_resource(server: McpServer, http: httpx.AsyncClient) -> tuple[str | None, str]:
    """The resource and authorization server the MCP server's protected-resource metadata names
    (at its own path, then at the host's root); the server's address (none, for an app's API) and
    known issuer where it names none. A resource that isn't the address or a part of it is not
    taken."""
    origin = urlsplit(server.resource)
    for url in (
        server.resource_metadata_url,
        _well_known(server.resource, "oauth-protected-resource"),
        f"{origin.scheme}://{origin.netloc}/.well-known/oauth-protected-resource",
    ):
        if url is None:
            continue
        try:
            metadata = _answer(await http.get(url))
        except OAuthError:
            continue
        named = metadata.get("authorization_servers")
        found = (
            [s for s in cast(list[object], named) if _https(s)] if isinstance(named, list) else []
        )
        if found:
            return _resource(server, metadata.get("resource")), str(found[0]).rstrip("/")
    return _unnamed(server), server.issuer


def _unnamed(server: McpServer) -> str | None:
    """The resource a server's sign-in names where its metadata names none: its address without
    the query it may carry (Atlassian's `?tools=all`)."""
    if not server.resource_by_default:
        return None
    return urlunsplit(urlsplit(server.resource)._replace(query=""))


def forget_registrations(provider: str) -> None:
    """Delete every registration the profile keeps with `provider` (its own and each address's,
    `paths.sign_in_registration`), once no connection needs it: a registration this Vault key
    can't open would refuse every later sign-in, and the next one registers again."""
    named = re.compile(rf"{re.escape(provider)}(-[0-9a-f]{{16}})?-registration\.json")
    folder = paths.credentials_dir()
    for kept in folder.glob(f"{provider}-*registration.json") if folder.is_dir() else ():
        if named.fullmatch(kept.name):
            kept.unlink(missing_ok=True)


def _same_issuer(named: object, issuer: str) -> bool:
    """Whether a sign-in server's metadata names `issuer`: the same address, an empty path the
    same as `/` (RFC 3986's normalisation), and a trailing `/` of no matter, as Mercury's and
    Navan's are written with one."""
    return isinstance(named, str) and _rooted(named).rstrip("/") == _rooted(issuer).rstrip("/")


def _rooted(url: str) -> str:
    parts = urlsplit(url)
    return parts._replace(path=parts.path or "/").geturl()


def _secret(server: McpServer, registration: _Registration, client_id: str) -> dict[str, str]:
    """A token or revocation request's `client_secret`, where `client_id` has one: Esoteria's
    client's from the key file (never kept in the profile), or one the server gave anyway."""
    if server.client is not None and server.client[0] == client_id:
        return {"client_secret": server.client[1]}
    secret = registration.secrets.get(client_id)
    return {"client_secret": secret} if secret else {}


def _naming(resource: str | None) -> dict[str, str]:
    """A sign-in request's `resource`, where it names one."""
    return {"resource": resource} if resource is not None else {}


def _resource(server: McpServer, named: object) -> str | None:
    """The resource the metadata names when it is the server's address or a part of it: the same
    origin, and a path the address starts with (an empty path the same as `/`, as RFC 3986 has
    it: Calendly's server is at its host, which it names with a closing slash); else what the
    server names by default."""
    if not isinstance(named, str):
        return _unnamed(server)
    given, address = urlsplit(named), urlsplit(server.resource)
    path, given_path = address.path or "/", given.path or "/"
    within = path == given_path or path.startswith(given_path.rstrip("/") + "/")
    same_origin = (given.scheme, given.netloc) == (address.scheme, address.netloc)
    return named if same_origin and within and not given.query else _unnamed(server)


def _well_known(url: str, name: str) -> str:
    """The well-known address of `name` for `url`, its path kept after the name (RFC 8414)."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}/.well-known/{name}{parts.path.rstrip('/')}"


def _load(server: McpServer) -> _Registration | None:
    """The profile's registration with the server; None when it has none. Raises
    CredentialsShut for one this Vault key can't open, which is not none."""
    try:
        kept = paths.sign_in_registration(server.provider, server.at)
        stored = json_object(read_private(kept))
    except CredentialsShut:
        raise
    except (FileNotFoundError, ValueError):
        return None
    clients, secrets = json_object(stored.get("clients")), json_object(stored.get("secrets"))
    revocation, resource = stored.get("revocation_endpoint"), stored.get("resource")
    return _Registration(
        authorization_endpoint=str(stored.get("authorization_endpoint", "")),
        token_endpoint=str(stored.get("token_endpoint", "")),
        revocation_endpoint=revocation if isinstance(revocation, str) else None,
        clients={str(uri): str(client) for uri, client in clients.items()},
        # A registration kept before resources were kept asked for the server's address.
        resource=resource if isinstance(resource, str) else _unnamed(server),
        secrets={str(client): str(secret) for client, secret in secrets.items()},
        scopes=tuple(str(scope) for scope in stored.get("scopes", [])),
    )


def _tokens(
    answer: dict[str, Any],
    *,
    client_id: str,
    now: float,
    before: Tokens | None = None,
    refreshes: bool = True,
) -> Tokens:
    """The tokens a token answer gives. Without a refresh token, a sign-in's access lasts as long
    as the answer says, or until it is refused when it says nothing; a server that refreshes must
    send one with a sign-in. Raises OAuthError."""
    access, refreshed = answer.get("access_token"), answer.get("refresh_token")
    if not isinstance(access, str):
        raise OAuthError("no_access_token", "The provider sent no access token.")
    lasts = answer.get("expires_in")
    expires_at = lasting(lasts, now=now)
    if not isinstance(refreshed, str):
        if before is None and refreshes:
            raise OAuthError("no_refresh_token", "The provider sent no refresh token.")
        refreshed = before.refresh_token if before else ""
    scopes = tuple(str(answer.get("scope", "")).split())
    return Tokens(
        access_token=access,
        refresh_token=refreshed,
        expires_at=expires_at,
        scopes=scopes or (before.scopes if before else ()),
        client_id=client_id,
    )


def _answer(response: httpx.Response) -> dict[str, Any]:
    """A sign-in server's JSON answer; raises OAuthError with its error code when it refused."""
    try:
        body: object = response.json()
    except ValueError:
        body = {}
    answer = json_object(body)
    if response.is_error:
        raise OAuthError(
            str(answer.get("error", response.status_code)), str(answer.get("error_description", ""))
        )
    return answer


def _https(value: object) -> bool:
    return isinstance(value, str) and value.startswith("https://")
