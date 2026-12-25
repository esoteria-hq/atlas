"""Integrity and 20 Dec catalog refresh checks for `atlas/hosted_mcp_catalog.json`."""

import re
from pathlib import Path
from urllib.parse import urlsplit

from atlas.hosted_mcp_catalog import presets
from atlas.store.connections import PROVIDER_NAMES

SKILLS_DIR = Path(__file__).resolve().parents[1] / "skills"
_TEMPLATE_VAR = re.compile(r"\$\{[^}]+\}")
_DISALLOWED_HOSTS = frozenset({"api.cursor.com", "cursor.sh", "localhost", "127.0.0.1", "0.0.0.0"})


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
