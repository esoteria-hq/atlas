# Fast wake is a Firecracker trial, not EC2 hibernation

Supersedes the rollout plan in
`docs/adr/2026-10-16-ec2-cloud-computers-preserve-running-state-during-idle-sleep.md`.

The goal was a cloud computer that wakes in seconds with its open pages still there, as Grok Bot's
Firecracker machine does. EC2 hibernation keeps memory but doesn't wake faster:

- our own AWS run measured 66.85 s for a memory restore against 51.28 s for a cold start
  (`.scratch/ec2-hibernation/aws-acceptance-2026-10-17.md`);
- an outside run on the same instance type reported a median of about three minutes;
- AWS doesn't support hibernation on Debian at all.

So hibernation stays off, and its Ubuntu 22.04 image is no longer built. Machines keep ordinary stop
and start on Debian 13.

Fast wake is tried instead with **`e2b-dev/runtime`**, E2B's open-source (Apache-2.0) Firecracker
engine, self-hosted on our own AWS account. AWS has offered nested virtualization on `m8i` and
`c8i` since February 2026, so no bare-metal host is needed. Because we host it, the user's logins
never go to a vendor, which was the reason the 2026-10-10 decision rejected hosted desktops.

The trial measures paused → usable, signed-in browser. Production moves only if the median is 5
seconds or less and nothing is lost over several days. That move gets its own decision record.

## Considered options

- **EC2 hibernation:** slower than a cold start, and limited to Ubuntu 22.04.
- **AWS Lambda MicroVMs:** about 2 s to resume, but an 8-hour total lifespan, ARM only, and about
  six times the hourly price.
- **E2B's hosted cloud:** the vendor would hold the user's logins.
- **Running Firecracker ourselves from scratch:** E2B's engine already does pause and resume with
  memory.
- **Tencent's CubeSandbox:** multi-node, but needed patches to run on AWS. It is the fallback if
  E2B's single-node edition proves limiting.

## Consequences

- E2B's self-hosted edition runs on one server. A switch means planning for that server failing,
  or moving to a multi-node engine.
- Saved sign-ins and the Vault don't depend on the trial. They work on today's machines.
