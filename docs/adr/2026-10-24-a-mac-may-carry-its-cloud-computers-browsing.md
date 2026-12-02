# A Mac may carry its cloud computer's browsing, over frames the engine passes unread

The cloud computer browses from an Amazon data-centre address in Ohio, which sites score badly:
pages that load at the user's desk answer it with Cloudflare checks, CAPTCHAs and 403s, and a
sign-in from Ohio to an account the user signs in to from India gets "is this you?" prompts or a
refusal. Each one stops the task at Take over. So a Mac may lend the cloud computer its own
internet connection, the **Mac route**, while the **Cloud route** stays the default.

- **Browser only.** Only Chrome on the cloud computer goes through the Mac route, through a proxy
  the cloud computer service runs on loopback. The terminal, package installs and every other
  program keep the Cloud route.
- **Web ports only.** The Mac opens TCP connections on ports 80 and 443 and nothing else; no UDP,
  QUIC or WebRTC is carried.
- **Never the user's networks.** The Mac resolves each host itself and connects only when every
  address it resolved is public, to exactly those addresses, each in order until one connects,
  never re-resolving.
  Loopback, private, link-local, CGNAT (100.64/10, so Tailscale), multicast, unspecified,
  documentation, and IPv6 unique-local and link-local addresses are refused: the route can't reach
  the user's home or office network, their VPN, or the Mac itself.
- **Off until switched on, per Device.** The switch belongs to one Mac and starts off. With two
  Macs switched on, the one that connected last carries the route; the one it replaced takes the
  route back only once no other Mac carries it, so two Macs never take it from each other in turn.
- **Falls back to the Cloud route.** When the Mac sleeps, Atlas quits, the line drops or the
  switch goes off, browsing carries on from the cloud and the step says so. A route change closes
  every open connection, so pages reconnect on the new route at once.
- **Bytes only.** The route carries the bytes of TLS connections Chrome makes; no password, cookie
  or token reaches the Mac or the server, so
  `docs/adr/2026-10-10-each-rep-has-a-cloud-computer-that-holds-no-tokens.md` still holds.

The path: Chrome → the cloud computer's proxy → its tunnel endpoint ⇄ the engine's relay ⇄ the
Mac's traffic line (a second WebSocket the Mac opens, as it opens the Device line in
`docs/adr/2026-10-10-the-server-asks-the-reps-mac-over-a-line-the-mac-opens.md`) ⇄ a socket the
Mac opens to the site. Many connections share one tunnel, so the tunnel speaks binary frames.

## The one exception to the wire contract

Every API request, response and event is otherwise a Pydantic model in `atlas/api/contracts/`.
Tunnel frames are not: they are binary, there are thousands a second while a page loads, and the
engine never reads them; its relay passes each WebSocket message from one side to the other
whole. The two ends that read them, the cloud computer service and desktop main, each have a
codec: `cloud_computer/cloud_computer/tunnel_frames.py` and `desktop/src/main/mac-route/frames.ts`.
Neither is generated from the other; instead both must pass one shared file of examples,
`cloud_computer/tests/tunnel_frames.json`: every example frame encodes to exactly its bytes and
decodes back, every bad frame is refused by both, and every frame the layout can't carry is
refused by both encoders. The file sits in the cloud computer's project because the
cloud-computer CI job runs only when `cloud_computer/**` changes, while the desktop's tests run
on every PR, so a change to the examples runs both codecs.

## The frames

One WebSocket binary message is one frame. Every frame starts with a one-byte type and a
four-byte big-endian stream id; the type's fields follow, and nothing may follow them. Integers
are big-endian and unsigned.

| Type | Byte | Stream | Fields after the header |
|---|---|---|---|
| `open` | 1 | the new stream | port (2 bytes, 1–65535), host length (1 byte, 1–253), host |
| `opened` | 2 | the stream | none |
| `data` | 3 | the stream | 0 to 65,536 bytes |
| `close` | 4 | the stream | none |
| `error` | 5 | the stream | reason code (1 byte) |
| `credit` | 6 | the stream | bytes granted (4 bytes, at least 1) |
| `ping` | 7 | 0 | nonce (4 bytes) |
| `pong` | 8 | 0 | the ping's nonce (4 bytes) |

- **Streams.** The cloud computer side chooses stream ids, from 1 up, never reusing one on the
  same tunnel; stream 0 carries only `ping` and `pong`. `open` asks the Mac to connect to a host,
  which is a DNS name or a bare IP literal (IPv6 without brackets) in ASCII letters, digits and
  `.-_:` only. The Mac answers `opened` or `error`.
- **Ending.** `close` means the sender will send no more `data` on that stream (a TCP
  half-close); the stream is gone once both ends have sent `close`. `error` ends it at once in
  both directions. A dropped tunnel ends every stream on it.
- **Credit.** Each end may send 256 KiB of `data` on a new stream (`INITIAL_CREDIT`) and then
  only as much more as the other end grants with `credit`, so one large download can't stall
  the other streams or make either end buffer without limit.
- **Reason codes**, closed and never reused: 1 `refused_port` (not 80 or 443), 2
  `refused_address` (a resolved address isn't public), 3 `resolve_failed`, 4 `connect_failed`,
  5 `too_many_streams` (over the Mac's cap), 6 `idle_timeout`, 7 `connection_lost` (the site's
  connection broke after `opened`), 8 `credit_exceeded` (the other end sent past its credit), 9
  `protocol_error` (a frame that doesn't fit the stream's state, such as `data` on an unknown
  stream). Why a whole tunnel ends (a newer Mac replaced it, the switch went off, the Mac signed
  out) is the WebSocket's close reason, not a frame.

A new frame type or reason is a change to both codecs and the example file in the same commit;
a decoder refuses a type or reason it doesn't know.

## Trade-offs

- **Sites attribute the work to the user's address.** That is the point for sign-ins, but every
  form sent and every failed check also comes from it, and sites see an Indian address, so they
  may change language, currency or prices. The switch says so in plain words.
- **Latency.** Each new connection crosses Ohio ⇄ India before its first byte, so pages load
  more slowly than on the Cloud route.
- **Upload bandwidth.** Every byte the cloud computer's browser loads leaves the Mac on its
  upload, which on home connections is the smaller direction; the stream cap and credit bound
  it. The AWS side costs nothing extra, since data into AWS is free.
- Whether the route clears blocks is measured: every challenge is counted per site, day and
  route.

## Considered options

- **A paid residential address service** (a proxy provider's pool of home addresses): not
  taken. It costs per gigabyte, the address belongs to a stranger rather than the user, so
  sign-ins still look new, and it waits on the per-route challenge counts showing the need.
- **Driving the user's real Chrome on the Mac** for blocked sites: not taken now. It would bring
  the user's own cookies and fingerprint, but it puts Atlas's clicks on the user's screen and
  profile and needs the Mac awake for every step; the Mac route lends only the address.
- **One WebSocket per proxied connection**: not taken. A page opens dozens of connections; each
  would pay its own TLS and gateway authentication round trips across Ohio ⇄ India, and the
  relay would juggle sockets instead of passing one line's messages through.

## Consequences

- The relay lives in the engine's API package, outside chat handling, and never reads a frame;
  the gateway already relays authenticated binary WebSockets, so it needs no change.
- Pings every minute keep Caddy's 300-second idle timeout from closing a quiet route. The relay
  writes them itself, a `ping` to each end, and passes the `pong`s on unread like any message, so
  each end ignores a `pong` it didn't ask for; an end that sends nothing within 30 seconds of a
  ping is treated as gone and the route ends.
- The terminal keeps the Cloud route, as
  `docs/adr/2026-10-11-terminal-workloads-can-reach-the-public-internet.md` describes.
- The switch is Mac-only for now; the main-process code is portable to Windows.
