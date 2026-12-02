"""Render destination-bound DNS exceptions for the cloud terminal/proxy UID firewall."""

import ipaddress
import sys
from pathlib import Path


def render(template: str, server: str, resolvers: str) -> str:
    # Validate substituted values; neither the server nor resolv.conf becomes nft code.
    server_address = str(ipaddress.IPv4Address(server or "127.0.0.1"))
    rules: list[str] = []
    for line in resolvers.splitlines():
        words = line.split()
        if len(words) < 2 or words[0] != "nameserver":
            continue
        address = ipaddress.ip_address(words[1])
        family = "ip" if address.version == 4 else "ip6"
        for transport in ("udp", "tcp"):
            rules.append(
                f'meta skuid {{ "cc-terminal", "tinyproxy" }} {family} daddr '
                f"{address} {transport} dport 53 accept"
            )
    return template.replace("@SERVER@", server_address).replace("@DNS@", "\n    ".join(rules))


if __name__ == "__main__":
    print(render(Path(sys.argv[1]).read_text(), sys.argv[2], Path("/etc/resolv.conf").read_text()))
