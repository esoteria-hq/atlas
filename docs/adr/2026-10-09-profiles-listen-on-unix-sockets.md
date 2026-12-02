# Profiles listen on Unix sockets, not loopback ports

Each profile's `atlas serve` listens on a Unix socket that only its own Linux user and the gateway
can open, instead of a numbered loopback port. Old Atlas gave every profile a port and fenced the
ports with nftables rules that `profilectl` rebuilt on every create and that only warned when
`nft` was missing; any loopback port is reachable by every local user unless that fence holds.
With sockets the file permissions are the fence, and there is no port to assign or collide.

## Considered options

- **Loopback ports with an nftables fence (old Atlas).** Rejected: the fence is a second system
  that has to stay right on every create, delete and boot, and a missed rebuild silently lets one
  profile reach another.
