"""Bind regional API and OAuth endpoints to fixed vendor maps, never arbitrary callback URLs."""

from dataclasses import replace
from urllib.parse import urlsplit

from atlas.apps import ApiRoute, App, EsoteriasApp, app_named
from atlas.integrations.oauth import OAuthApp, OAuthError


def region_for_domain(entry: App, domain: str) -> str:
    """Return the region whose exact API origin is `domain`; reject every other address."""
    route = entry.route
    if not isinstance(route, ApiRoute):
        raise OAuthError("invalid_region", "This connection has no regional API.")
    for region, base in route.region_bases.items():
        parsed = urlsplit(base)
        if domain == f"{parsed.scheme}://{parsed.netloc}":
            return region
    raise OAuthError("invalid_region", f"{entry.name} returned an unrecognized API domain.")


def regional_app(app: OAuthApp, at: str | None) -> OAuthApp:
    """Choose registered OAuth endpoints from an API base or verified token domain."""
    entry = app_named(app.provider)
    if entry is None or not isinstance(entry.route, ApiRoute):
        return app
    route, sign_in = entry.route, entry.route.sign_in
    if not isinstance(sign_in, EsoteriasApp) or not sign_in.authorities:
        return app
    region = next((key for key, base in route.region_bases.items() if base == at), None)
    if region is None:
        region = region_for_domain(entry, at) if at else "us"
    authority = sign_in.authorities[region]
    return replace(
        app, authorize_url=authority + "/oauth/v2/auth", token_url=authority + "/oauth/v2/token"
    )


def checked_domain(app: OAuthApp, domain: object) -> str:
    """Validate the API domain against the selected authority before saving any credential."""
    entry = app_named(app.provider)
    if entry is None or not isinstance(entry.route, ApiRoute) or not entry.route.region_bases:
        return ""
    if not isinstance(domain, str):
        raise OAuthError("invalid_region", f"{entry.name} sent no API domain.")
    region = region_for_domain(entry, domain)
    sign_in = entry.route.sign_in
    if (
        isinstance(sign_in, EsoteriasApp)
        and app.token_url != sign_in.authorities[region] + "/oauth/v2/token"
    ):
        raise OAuthError("invalid_region", "Connect again using the account's actual data center.")
    return domain
