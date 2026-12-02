// Whether an address the Mac resolved is on the public internet, the only kind the Mac route
// connects to (docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md): never
// loopback, private, link-local, CGNAT (Tailscale), multicast, unspecified, documentation or
// otherwise reserved space, IPv6 unique-local or link-local, nor any IPv6 form that carries an
// IPv4 address (mapped, NAT64, 6to4), whatever it carries. The cloud computer's public_address.py
// judges alike: both pass cloud_computer/tests/public_addresses.json. The sign-in page of an app at
// the user's own address is held to it too (`sign-in.ts`).
import { isIPv4, isIPv6 } from "node:net";

type Range = readonly [base: bigint, prefix: number];

const V4_REFUSED: readonly Range[] = [
  v4("0.0.0.0", 8), // this network, unspecified
  v4("10.0.0.0", 8),
  v4("100.64.0.0", 10), // CGNAT, Tailscale
  v4("127.0.0.0", 8),
  v4("169.254.0.0", 16),
  v4("172.16.0.0", 12),
  v4("192.0.0.0", 24), // protocol assignments
  v4("192.0.2.0", 24), // documentation
  v4("192.88.99.0", 24), // 6to4 relays
  v4("192.168.0.0", 16),
  v4("198.18.0.0", 15), // benchmarking
  v4("198.51.100.0", 24), // documentation
  v4("203.0.113.0", 24), // documentation
  v4("224.0.0.0", 4), // multicast
  v4("240.0.0.0", 4), // reserved, broadcast
];

// Inside 2000::/3, the only global unicast space; everything outside it is refused, IPv4-mapped
// and NAT64 addresses included.
const V6_REFUSED: readonly Range[] = [
  v6("2001::", 23), // protocol assignments: Teredo, benchmarking, ORCHID
  v6("2001:db8::", 32), // documentation
  v6("2002::", 16), // 6to4, carrying an IPv4 address
  v6("3fff::", 20), // documentation
];
const V6_GLOBAL = v6("2000::", 3);

/** Whether `address`, an IP literal as the resolver answered it, is public; anything else is
 * refused, a zoned IPv6 address (`fe80::1%en0`) included. */
export function isPublicAddress(address: string): boolean {
  if (isIPv4(address)) return !V4_REFUSED.some((range) => within(v4Bits(address), range, 32));
  if (!isIPv6(address) || address.includes("%")) return false;
  const bits = v6Bits(address);
  return within(bits, V6_GLOBAL) && !V6_REFUSED.some((range) => within(bits, range));
}

function within(bits: bigint, [base, prefix]: Range, width = 128): boolean {
  const shift = BigInt(width - prefix);
  return bits >> shift === base >> shift;
}

function v4(address: string, prefix: number): Range {
  return [v4Bits(address), prefix];
}

function v6(address: string, prefix: number): Range {
  return [v6Bits(address), prefix];
}

function v4Bits(address: string): bigint {
  return address.split(".").reduce((bits, octet) => (bits << 8n) | BigInt(Number(octet)), 0n);
}

/** A valid IPv6 literal's 128 bits, a dotted IPv4 tail included. */
function v6Bits(address: string): bigint {
  let text = address.toLowerCase();
  const dotted = text.lastIndexOf(":") + 1;
  if (text.includes(".", dotted)) {
    const tail = v4Bits(text.slice(dotted));
    text = `${text.slice(0, dotted)}${(tail >> 16n).toString(16)}:${(tail & 0xffffn).toString(16)}`;
  }
  const [head = "", rest] = text.split("::");
  const groups = (part: string | undefined) => (part ? part.split(":") : []);
  const before = groups(head);
  const after = groups(rest);
  const all =
    rest === undefined
      ? before
      : [...before, ...Array<string>(8 - before.length - after.length).fill("0"), ...after];
  return all.reduce((bits, group) => (bits << 16n) | BigInt(parseInt(group, 16)), 0n);
}
