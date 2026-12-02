# The browser proxy, the Cloud route and the Mac route

The one proxy every Chrome browses through and its two routes, Web Bot Auth signing, the Mac route's tunnel frames and `/tunnel`, the user's clock and the clock and languages a Chrome keeps (`browsing_place.py`). Moved from `cloud_computer/AGENTS.md`.

- `browser_proxy.py` is the one proxy every Chrome the service starts browses through, on a
  loopback port the service opens as it starts: CONNECT for HTTPS, absolute-address requests for
  plain HTTP (asked to close after one answer). The Cloud route carries any port, as Chrome did
  before the proxy; the Mac route only 80 and 443. Each connection goes out by the proxy's `Route` (the Cloud route unless given another; `use` swaps it and
  closes every open connection). The Cloud route resolves the host and connects only when every
  address is public (`public_address.py`, shared with the feed reader; it and desktop main's
  `mac-route/public-address.ts` both pass `tests/public_addresses.json`), to exactly those
  addresses; the firewall still applies, since the service is Chrome's user. Chrome runs with
  QUIC off and the profile's WebRTC policy set to `disable_non_proxied_udp` (Chrome 155 ignores
  the switch of that name), so no page reaches a site around the proxy. Chrome's default bypass
  stays in production: loopback (the service, pages the terminal serves) and link-local go
  direct, under the firewall; tests pass `carry_loopback` so the local pages go through it, and
  so does the service on the user's own computer, whose Cloud route then refuses them
  (`docs/guides/cloud-computer/this-computer.md`).
  A refused or failed plain HTTP request gets no answer, so Chrome reports a network error as
  it did when the firewall refused it, not a 403 page that would read as a site's challenge.
  Chrome hears only that the proxy didn't open a site, so the proxy keeps why in Chrome's own
  words (`explain`: a name that didn't resolve, a refused connection or address, a port not
  carried) and a page that couldn't be opened names that reason, as it did before the proxy.
  After validating the complete DNS answer, the Cloud route races only its numeric addresses
  250 ms apart and closes all losing connections; a stalled first address cannot consume the
  whole budget while another is reachable. The original open deadline and private-address
  refusal remain (`docs/adr/2026-10-26-browser-connections-race-validated-addresses.md`).

- `web_bot_auth.py` signs each Chrome's page loads and API calls (`Document`, `XHR`, `Fetch`)
  with Atlas's Web Bot Auth key when `--web-bot-auth-file` names one: its own browser-wide CDP
  `Fetch` session, opened as Chrome starts, adds `Signature-Agent`, `Signature-Input` and
  `Signature` before the proxy sees the request, so both routes carry them. Only requests to
  public sites are signed: not to a loopback, private or link-local address, nor a name a network
  keeps for itself (`localhost`, `.local`, `.internal`). Browsing never waits
  on it: no hook, a request it can't sign, or a dropped connection all mean unsigned. Its tests
  match Cloudflare's reference test vector byte for byte and verify real Chrome's requests with
  an independent RFC 9421 verifier
  (`docs/adr/2026-10-29-the-cloud-browser-signs-its-requests-with-atlass-key.md`).

- `tunnel_frames.py` encodes and decodes the Mac route's binary tunnel frames, the one message
  shape that isn't a Pydantic contract; it and desktop main's `mac-route/frames.ts` both pass
  `tests/tunnel_frames.json` (`docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md`).

- `tunnel_routes.py` serves `/tunnel`, the WebSocket the engine's relay attaches for a Mac,
  checking the key itself as `/screen` does (WebSockets pass by the HTTP guard; refused with
  4403). One tunnel at a time: a new attach replaces the last, closed with 4409 and the reason,
  and while one is attached the proxy uses the Mac route (`mac_route.py`), the Cloud route
  (`proxy.cloud`) again when it goes; either change closes every open connection. `GET
  /browsing-route` answers `{"route": "cloud" | "mac"}` without keeping the machine awake, as
  `/activity` does. `mac_route.py` carries each proxied connection as a stream (ids from 1, never
  reused), waits for `opened` or `error` within the proxy's own open deadline, sends `data` only
  within the credit the Mac granted and grants the Mac more only as Chrome takes what it sent,
  and answers `ping`. A Mac's `error` before `opened` reads to Chrome as reaching the site would
  have: `refused_*` as a refused connection, `resolve_failed` as a name not resolved. When the
  tunnel ends, every stream on it fails at once. Tests stand a fake Mac (`tests/fake_mac.py`) at
  the far end, which opens real sockets: the address-echo pages show its sockets' addresses.

- `rep_clock.py` keeps the user's clock: the guard hears `Atlas-Rep-Timezone` on every keyed <!-- allow-word: rep -->
  request and keeps it only when it is a zone's name (letter-led parts, at most three, no dots)
  and a compiled zone file in `/usr/share/zoneinfo`; anything else is ignored and the last good
  zone stays (`TZ` reaches every program started, so no path or stray line may). Each command
  and native/dock app started then gets `TZ`; the terminal runner checks the zone again on its
  socket. A Chrome keeps the user's zone only on the Mac route, or while the Cloud route's exit
  is unknown (`browsing_place.py`).

- `browsing_place.py` says what clock and languages a Chrome keeps as it starts: those of where
  its browsing comes out (`Place`: a zone and its country, by tzdata's `zone.tab`; languages
  `en-<country>,en`, as `--accept-lang` and the profile's `intl.accept_languages`). The Mac route
  keeps the user's zone; the Cloud route keeps where the machine's own address is, which
  `CloudExit` asks ipinfo.io and ipwho.is at once, once as the service starts, taking ipinfo's
  answer and ipwho's when it has none (5 s and 64 KiB at most, the body read whole); a request
  that may start a task's Chrome waits up to 6 s for it before `Browsers`' lock, so other tasks
  go on; none known, the user's zone stays; tried again after 5 minutes. `cli serve` passes one;
  tests pass a fake or none. A running Chrome on another place's clock than a new one would keep
  (the route changed, the exit became known) starts again, on its last page, at the first
  request of a run other than the one that last took its turn and hasn't let go
  (`Turns.starts_run`: a run quiet for minutes on model calls keeps it, and the turn an approved
  parked send takes isn't a run's, `take(run=False)`), with no turn held,
  nothing parked, no download under way and nothing else of the task running
  (`Browsers._on_another_clock`; a download counts as `in_use`, so an idle close waits for it
  too). Each `Page` answer carries the zone (`time_zone`), so the engine tells the model when a
  page's times, shown or typed, aren't the user's (`docs/adr/2026-11-09-the-cloud-browser-keeps-the-clock-of-where-it-browses-from.md`).
