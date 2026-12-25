"""Integrity and 20 Dec catalog refresh checks for `atlas/hosted_mcp_catalog.json`."""

import re
from pathlib import Path
from urllib.parse import urlsplit

from atlas.hosted_mcp_catalog import presets
from atlas.store.connections import PROVIDER_NAMES

SKILLS_DIR = Path(__file__).resolve().parents[1] / "skills"
_TEMPLATE_VAR = re.compile(r"\$\{[^}]+\}")
_DISALLOWED_HOSTS = frozenset({"api.cursor.com", "cursor.sh", "localhost", "127.0.0.1", "0.0.0.0"})


def test_dec_20_verified_presets_present_and_superhuman_refreshed() -> None:
    by_id = {preset.id: preset for preset in presets()}

    superhuman = by_id["mcp-mail"]
    assert superhuman.name == "Superhuman Mail"
    assert superhuman.url == "https://mcp.mail.superhuman.com/mcp"
    assert superhuman.auth == "oauth"
    assert superhuman.starts_on is True
    assert set(superhuman.advertised_scopes) >= {"openid", "email", "profile", "offline_access"}

    expected_new = {
        "browserless": ("Browserless", "https://mcp.browserless.io/mcp", "oauth"),
        "omneky": ("Omneky", "https://mcp.omneky.com/mcp", "oauth"),
        "shop-by-razorpay": (
            "Shop by Razorpay",
            "https://merchants.agent.razorpay.com/mcp",
            "oauth",
        ),
        "writer": ("Writer", "https://api.writer.com/v1/mcp", "oauth"),
    }
    for preset_id, (name, url, auth) in expected_new.items():
        preset = by_id[preset_id]
        assert preset.name == name
        assert preset.url == url
        assert preset.auth == auth
        assert preset.starts_on is True
        guide = SKILLS_DIR / preset.guide / preset.reference
        assert guide.is_file(), f"Missing reference guide for {preset_id}: {guide}"
        text = guide.read_text(encoding="utf-8")
        assert text.startswith(f"# {name} in Atlas\n")
        assert url in text
        assert f"Capability context: {preset.about}\n" in text


def test_catalog_has_no_disallowed_urls_templates_duplicates_or_native_shadowing() -> None:
    entries = presets()
    ids = [p.id for p in entries]
    urls = [p.url for p in entries]
    assert len(ids) == len(set(ids))
    assert len(urls) == len(set(urls))

    native_ids = set(PROVIDER_NAMES)
    assert not (set(ids) & native_ids)

    for preset in entries:
        parts = urlsplit(preset.url)
        assert parts.scheme == "https", preset.id
        assert parts.hostname is not None, preset.id
        host = parts.hostname.lower()
        assert host not in _DISALLOWED_HOSTS, f"{preset.id}: {host}"
        assert not host.endswith(".cursor.sh"), preset.id
        assert not _TEMPLATE_VAR.search(preset.url), preset.id
