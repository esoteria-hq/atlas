"""Unit tests for Cloud Computer RAM-only tailnet Chrome launch builder."""

from __future__ import annotations

from pathlib import Path

import pytest

from cloud_computer.tailnet_browser import (
    DEFAULT_TAILNET_RESOLVER,
    TailnetBrowserConfig,
    build_ca_env,
    build_host_resolver_rules,
    build_tailnet_chrome_launch,
    resolve_ram_profile_dir,
)


def test_build_tailnet_chrome_launch_enforces_ram_incognito_dns_and_ca(tmp_path: Path) -> None:
    ca_bundle = tmp_path / "trusted_ca_bundle.pem"
    launch = build_tailnet_chrome_launch(
        TailnetBrowserConfig(
            session_id="sess_abc123",
            magic_dns_suffix="tail999.ts.net",
            split_dns_domains=("corp.internal", "*.git.internal"),
            ca_bundle_path=ca_bundle,
            ram_root=tmp_path,
        ),
        base_env={"PATH": "/usr/bin"},
    )

    assert "--incognito" in launch.args
    assert f"--user-data-dir={tmp_path / 'atlas-tailnet-sess_abc123'}" in launch.args
    assert "--disk-cache-size=0" in launch.args
    assert launch.user_data_dir == tmp_path / "atlas-tailnet-sess_abc123"

    resolver_arg = next(arg for arg in launch.args if arg.startswith("--host-resolver-rules="))
    assert f"MAP *.ts.net {DEFAULT_TAILNET_RESOLVER}" in resolver_arg
    assert f"MAP *.tail999.ts.net {DEFAULT_TAILNET_RESOLVER}" in resolver_arg
    assert f"MAP corp.internal {DEFAULT_TAILNET_RESOLVER}" in resolver_arg
    assert f"MAP *.corp.internal {DEFAULT_TAILNET_RESOLVER}" in resolver_arg
    assert f"MAP git.internal {DEFAULT_TAILNET_RESOLVER}" in resolver_arg

    assert launch.env["PATH"] == "/usr/bin"
    assert launch.env["SSL_CERT_FILE"] == str(ca_bundle)
    assert launch.env["NODE_EXTRA_CA_CERTS"] == str(ca_bundle)
    assert launch.env["CURL_CA_BUNDLE"] == str(ca_bundle)
    assert launch.env["REQUESTS_CA_BUNDLE"] == str(ca_bundle)


def test_resolve_ram_profile_dir_sanitizes_session_id(tmp_path: Path) -> None:
    profile_dir = resolve_ram_profile_dir("../../escape/attempt", ram_root=tmp_path)
    assert profile_dir.parent == tmp_path
    assert ".." not in profile_dir.name
    assert "/" not in profile_dir.name

    with pytest.raises(ValueError):
        resolve_ram_profile_dir("   ///   ", ram_root=tmp_path)


def test_build_host_resolver_rules_rejects_injected_domains_and_resolvers() -> None:
    with pytest.raises(ValueError):
        build_host_resolver_rules(split_dns_domains=("corp.internal, MAP * evil.com",))
    with pytest.raises(ValueError):
        build_host_resolver_rules(resolver_host="100.100.100.100, MAP * 1.2.3.4")


def test_build_ca_env_omits_ca_vars_when_bundle_is_none() -> None:
    env = build_ca_env(None, base_env={"LANG": "en_US.UTF-8"})
    assert env == {"LANG": "en_US.UTF-8"}
    assert "SSL_CERT_FILE" not in env
    assert "NODE_EXTRA_CA_CERTS" not in env
