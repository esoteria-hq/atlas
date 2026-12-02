# A self-hosted Atlas runs its cloud computer in Docker

Status: accepted (2026-11-28, ESO-589).

A Self-hosted Atlas runs on the user's own computer, with no Esoteria server, no machine broker and
no AWS. Its engine still needs a cloud computer for the browser, the terminal, files and the
Screen. Hosted Atlas gets one from the broker on EC2, and that stays as it is.

## Decision

- **The same machine, in Docker.** `atlas cloud-computer docker` (`atlas/cloud_computer_docker.py`)
  builds `infra/cloud-computer/conformance/`'s Debian image and runs the machine EC2 runs, set up
  by `provision.sh install`, in one container, `atlas-cloud-computer`. Nothing in `cloud_computer/`
  changes for it. Its files live on the volume `atlas-cloud-computer-data`, it restarts with the
  computer (`--restart unless-stopped`), and its service is published on `127.0.0.1` only.
- **Privileged.** systemd as PID 1 and the machine's nftables firewall need it, as conformance's
  container does. The firewall admits only Docker's bridge gateway, which is where a published
  port's connections arrive from.
- **Its code comes from the checkout, not a release server.** There is no release endpoint, so the
  machine forgets the server's address after setup and boots without waiting for one. Each run
  compares a digest of the checkout's `cloud_computer/` and `infra/cloud-computer/` with the one
  it was set up from, and sets it up again when they differ. So the machine never runs older code
  than the engine that calls it, which keeps `cloud_computer/wire.json`'s promise.
- **A new key every run, used only once it works.** The machine gets the new key's hash, must
  answer `/activity` with the key on its published address, and only then does the profile get
  the address and key. A failed step leaves the profile's settings as they were.
- **One per computer.** Asking for another address or port while the container exists is refused
  with how to remove it, so the engine never points where nothing listens.

## Consequences

- **The wall is weaker than EC2's.** A website or command that escaped Chrome's sandbox or the
  terminal's bubblewrap, and then the privileged container, would reach the user's own computer,
  not a throwaway machine. The firewall still keeps the browser and terminal off private networks,
  the host's included.
- **The engine reads the cloud computer at start**, so `atlas serve` restarts after the command.
- **Not proven yet:** Docker Desktop on a Mac and Apple silicon's Chromium
  (`infra/cloud-computer/try-on-a-mac.sh` tries them), and coding agents, whose way back to the
  engine's model relay the firewall blocks.
