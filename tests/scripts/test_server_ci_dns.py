"""The CI server uses the production DNS stub while preserving the runner's upstream DNS."""

from pathlib import Path

import pytest

from infra.server.ci_dns import configure_stub


@pytest.mark.parametrize("upstream", ["127.0.0.100", "168.63.129.16", "2001:4860:4860::8888"])
def test_preserves_the_runners_nameserver_behind_the_stub(tmp_path: Path, upstream: str) -> None:
    resolv = tmp_path / "resolv.conf"
    dropin = tmp_path / "resolved.conf.d" / "atlas-ci.conf"
    resolv.write_text(f"# runner DNS\nnameserver {upstream}\nsearch runner.internal\n")

    configure_stub(resolv, dropin)

    assert dropin.read_text() == f"[Resolve]\nDNS={upstream}\nDNSStubListener=yes\n"


def test_keeps_all_upstreams_but_never_forwards_the_stub_to_itself(tmp_path: Path) -> None:
    resolv = tmp_path / "resolv.conf"
    dropin = tmp_path / "atlas-ci.conf"
    resolv.write_text(
        "nameserver 127.0.0.53\nnameserver 127.0.0.54\nnameserver 127.0.0.100\n"
        "nameserver 168.63.129.16\nnameserver 127.0.0.100\n"
    )

    configure_stub(resolv, dropin)

    assert dropin.read_text() == "[Resolve]\nDNS=127.0.0.100 168.63.129.16\nDNSStubListener=yes\n"
    resolv.write_text("nameserver 127.0.0.53\n")
    configure_stub(resolv, dropin)
    assert "DNS=127.0.0.100 168.63.129.16\n" in dropin.read_text()


def test_an_existing_stub_keeps_its_resolved_configuration(tmp_path: Path) -> None:
    resolv = tmp_path / "resolv.conf"
    dropin = tmp_path / "atlas-ci.conf"
    resolv.write_text("nameserver 127.0.0.53\n")

    configure_stub(resolv, dropin)

    assert not dropin.exists()


@pytest.mark.parametrize("contents", ["search runner.internal\n", "nameserver invalid\n"])
def test_invalid_dns_fails_before_changing_configuration(tmp_path: Path, contents: str) -> None:
    resolv = tmp_path / "resolv.conf"
    dropin = tmp_path / "atlas-ci.conf"
    resolv.write_text(contents)
    dropin.write_text("existing configuration\n")

    with pytest.raises(ValueError):
        configure_stub(resolv, dropin)

    assert dropin.read_text() == "existing configuration\n"
