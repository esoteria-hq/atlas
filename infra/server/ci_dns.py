"""Keep a CI runner's upstream DNS behind the same resolved stub the server uses."""

from ipaddress import ip_address
from pathlib import Path

STUBS = {"127.0.0.53", "127.0.0.54"}


def configure_stub(resolv: Path, dropin: Path) -> None:
    """Capture upstreams before installing resolved can replace resolv.conf. An existing stub
    keeps its resolved configuration; missing or invalid nameservers fail before any write.
    """
    servers = [
        str(ip_address(words[1]))
        for line in resolv.read_text().splitlines()
        if (words := line.split()) and words[0] == "nameserver" and len(words) > 1
    ]
    if not servers:
        raise ValueError(f"No nameservers in {resolv}")
    upstreams = list(dict.fromkeys(server for server in servers if server not in STUBS))
    if upstreams:
        dropin.parent.mkdir(parents=True, exist_ok=True)
        dropin.write_text(f"[Resolve]\nDNS={' '.join(upstreams)}\nDNSStubListener=yes\n")


if __name__ == "__main__":
    configure_stub(Path("/etc/resolv.conf"), Path("/etc/systemd/resolved.conf.d/atlas-ci.conf"))
