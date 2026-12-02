# A cloud computer takes its release from the server as it boots

Each rep's cloud computer runs the server's current release of its service. The machine broker
(`atlas machines`, a root service on the server) is the only thing that holds AWS permissions: the
server's instance role, scoped to instances tagged as cloud computers. It creates, wakes, puts to
sleep and deletes each profile's machine, and a profile reaches it only over its Unix socket, where
the kernel says which profile is asking. Profiles never load it or boto3, and the broker reaches the
engine through nothing but `atlas.paths` (both `[tool.importlinter]`).

The machine itself has no instance role and no instance metadata, so it can't fetch anything from
AWS. Instead, as it boots it asks the broker's release endpoint, on the server's private address, for its key's
hash and the release's service bundle, and installs the bundle before its service starts. The endpoint
knows each machine by its private address, which AWS doesn't let another machine send from. Nothing
secret crosses: a hash, and code the server already runs. So a new release reaches a machine the
next time it wakes, and a machine awake during a deploy keeps its release until it sleeps.

## Considered options

- **AWS Systems Manager (Run Command) pushes each release.** Rejected: its agent needs an instance
  role on the machine, which is exactly what it must not have.
- **User data with a link to the release in S3.** Rejected: with instance metadata switched off the
  machine can't read its own user data, and an S3 link would need its own credentials.
- **Bake each release into a new machine image.** Rejected: every deploy would rebuild every
  machine's system disk, and wake time would depend on how fresh the image is.
- **The server pushes the release over the service's port.** Rejected: the profile reaches that
  port with the cloud computer's key, so an install route there would let a profile replace the
  code its own guard runs.

## Consequences

- The release endpoint listens on the server's private address (port 8791). The cloud computers' security group
  reaches it, and nothing else does.
- A machine whose boot couldn't reach the endpoint runs the release it already had. The broker still
  counts it ready once its service answers.
- The machine image only needs Chrome and the system around the service. The service itself comes
  from the server.
