# Atlas's coding agent reaches the model relay through the gateway

Atlas's coding agent (OpenCode on the cloud computer) calls Atlas's default model through the
engine's model relay, so the cloud computer never holds a model key. Its calls go out the way the
terminal already goes out, to a public address: the server's own domain, at
`POST https://<domain>/model-relay/<profile>/v1/responses`. The gateway sends such a request on to
the profile its path names without a Device's key, carrying the coding job's token untouched, and
the profile checks the token (`atlas.api.model_relay`), minted for one job and revoked at its end.
A path naming no profile, or a token the profile refuses, counts toward the gateway's throttle as
a wrong key does.

The cloud computer has never opened a connection to the server: the firewall lets the terminal
reach only public addresses, and the service's user only replies to the server's own calls on
port 8790. Every other conversation between them is the engine calling in, the Mac's tunnel
included. A model call is the coding agent's own outgoing request, made from inside the
terminal's sandbox by a program we don't control, so it has to be an address OpenCode can call.

## Considered options

- **A loopback relay on the cloud computer, carried back to the engine over a socket the engine
  attaches (the Mac tunnel's shape).** The machine would keep its no-outgoing rule, but the engine
  would have to hold a socket open to every cloud computer running a job for hours, from a process
  that isn't the run, and reattach it across restarts and sleep; the terminal would also need a
  new loopback port opened in the firewall.
- **Open the firewall to the server's private address.** The profile listens only on its Unix
  socket, so a private listener would need a new multi-profile service on the server that knows
  which machine is whose: a second gateway.

## Consequences

- One new door on the gateway, of the admin link's kind: it names a profile and the profile
  checks its own secret. The token is a long random value kept only as its SHA-256, live only
  while its job runs.
- The same address serves Atlas's coding agent wherever it runs, the user's Mac included.
- The engine has to know its public address to give the coding agent; the coding job's launch
  (ticket 03 of `.scratch/coding-agents/`) takes it from where the server keeps it.
