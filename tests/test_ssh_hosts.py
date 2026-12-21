"""Tests for the OpenSSH `~/.ssh/config` parser (`atlas.ssh_hosts`)."""

from __future__ import annotations

from pathlib import Path

import pytest

from atlas.ssh_hosts import SshHostConfig, parse_ssh_config

pytestmark = pytest.mark.no_database


def test_parse_basic_hosts_and_defaults(tmp_path: Path) -> None:
    ssh_dir = tmp_path / ".ssh"
    ssh_dir.mkdir()
    cfg = ssh_dir / "config"
    cfg.write_text(
        """
        # Top comment
        Host gpu-box
            HostName 10.0.0.42
            User ubuntu
            Port 2222
            IdentityFile ~/.ssh/id_gpu
            ProxyJump bastion

        Host plain-box
            # Defaults: HostName=plain-box, Port=22
            User alice
        """,
        encoding="utf-8",
    )

    parsed = parse_ssh_config(cfg)
    assert parsed == [
        SshHostConfig(
            alias="gpu-box",
            hostname="10.0.0.42",
            user="ubuntu",
            port=2222,
            identity_file="~/.ssh/id_gpu",
            proxy_jump="bastion",
        ),
        SshHostConfig(
            alias="plain-box",
            hostname="plain-box",
            user="alice",
            port=22,
            identity_file=None,
            proxy_jump=None,
        ),
    ]


def test_first_match_semantics_and_wildcards(tmp_path: Path) -> None:
    ssh_dir = tmp_path / ".ssh"
    ssh_dir.mkdir()
    cfg = ssh_dir / "config"
    cfg.write_text(
        """
        Host prod-1 prod-2 *.prod !prod-2
            User early-user

        Host prod-1
            HostName 10.1.0.1
            User late-user-ignored
            Port=2201
            ProxyJump none

        Host prod-2
            HostName = 10.1.0.2
            User prod2-user
            ProxyJump jump-host

        Host *
            User fallback-user
            Port 2299
            IdentityFile "~/.ssh/my default key"
            ProxyJump global-jump
        """,
        encoding="utf-8",
    )

    parsed = parse_ssh_config(cfg)
    assert [entry.alias for entry in parsed] == ["prod-1", "prod-2"]
    # prod-1 matched the first block so User is early-user, Port is 2201, ProxyJump none -> None.
    assert parsed[0] == SshHostConfig(
        alias="prod-1",
        hostname="10.1.0.1",
        user="early-user",
        port=2201,
        identity_file="~/.ssh/my default key",
        proxy_jump=None,
    )
    # prod-2 was excluded by !prod-2 in block 1, so it gets prod2-user and fallback port 2299.
    assert parsed[1] == SshHostConfig(
        alias="prod-2",
        hostname="10.1.0.2",
        user="prod2-user",
        port=2299,
        identity_file="~/.ssh/my default key",
        proxy_jump="jump-host",
    )


def test_syntax_variants_comments_invalid_port_and_match(tmp_path: Path) -> None:
    ssh_dir = tmp_path / ".ssh"
    ssh_dir.mkdir()
    cfg = ssh_dir / "config"
    cfg.write_text(
        """
        HOST dev-box
            hostname=dev.internal # inline comment
            user = "dev user"
            port notanumber
            identityfile="~/.ssh/key with space"

        Match host dev-box exec "true"
            Port 9999
            User match-must-not-leak

        Host ?-wildcard star-* !negated
            HostName ignored.example.com
        """,
        encoding="utf-8",
    )

    parsed = parse_ssh_config(cfg)
    assert parsed == [
        SshHostConfig(
            alias="dev-box",
            hostname="dev.internal",
            user="dev user",
            port=22,
            identity_file="~/.ssh/key with space",
            proxy_jump=None,
        )
    ]


def test_include_globs_cycle_protection_and_traversal_blocking(tmp_path: Path) -> None:
    ssh_dir = tmp_path / ".ssh"
    conf_d = ssh_dir / "config.d"
    conf_d.mkdir(parents=True)

    outside = tmp_path / "outside.conf"
    outside.write_text("Host escaped\n  HostName 1.2.3.4\n", encoding="utf-8")

    # Symlink inside ~/.ssh pointing outside must also be rejected.
    symlink_escape = conf_d / "99-escape.conf"
    symlink_escape.symlink_to(outside)

    (conf_d / "01-alpha.conf").write_text(
        """
        Include config.d/02-beta.conf
        Host alpha
            HostName 10.0.1.1
            User alpha-user
        """,
        encoding="utf-8",
    )
    (conf_d / "02-beta.conf").write_text(
        """
        # Cycle back to 01-alpha.conf must terminate cleanly.
        Include config.d/01-alpha.conf
        Host beta
            HostName 10.0.1.2
            Port 2202
        """,
        encoding="utf-8",
    )

    cfg = ssh_dir / "config"
    cfg.write_text(
        f"""
        Include ../outside.conf {outside}
        Include config.d/*.conf

        Host root-box
            HostName 10.0.0.1
        """,
        encoding="utf-8",
    )

    parsed = parse_ssh_config(cfg)
    aliases = [entry.alias for entry in parsed]
    assert aliases == ["beta", "alpha", "root-box"]
    assert "escaped" not in aliases


def test_missing_config_returns_empty(tmp_path: Path) -> None:
    assert parse_ssh_config(tmp_path / "does-not-exist") == []
