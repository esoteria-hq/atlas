"""Which internet addresses are public: the only ones the feed reader and the browsing proxy's
Cloud route connect to, so neither reaches instance metadata, a private network or loopback."""

from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network

type IPAddress = IPv4Address | IPv6Address

# The 6to4 relays' anycast block (deprecated by RFC 7526), which Python still counts as global.
_SIX_TO_FOUR_RELAYS = IPv4Network("192.88.99.0/24")
# IPv6 documentation (RFC 9637, 2024): only Python releases after it count it as not global.
_IPV6_DOCUMENTATION = IPv6Network("3fff::/20")
# NAT64's well-known prefix (RFC 6052): an IPv4 address in its last 32 bits.
_NAT64 = IPv6Network("64:ff9b::/96")


def is_public(address: IPAddress) -> bool:
    """Globally routed unicast, and not an IPv4 address wrapped in IPv6 (which a socket would
    reach as the IPv4 address it wraps). Well-known NAT64, which an IPv6-only network's DNS64
    answers for an IPv4-only site, is judged by the IPv4 address its gateway reaches."""
    if isinstance(address, IPv6Address) and address in _NAT64:
        return is_public(IPv4Address(int(address) & 0xFFFFFFFF))
    return (
        address.is_global
        and not address.is_multicast
        and not address.is_reserved
        and getattr(address, "ipv4_mapped", None) is None
        and address not in _SIX_TO_FOUR_RELAYS
        and address not in _IPV6_DOCUMENTATION
    )
