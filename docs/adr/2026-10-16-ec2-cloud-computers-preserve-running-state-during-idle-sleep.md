# EC2 cloud computers preserve running state during idle sleep

Keep one EC2 cloud computer per Profile and add opt-in hibernation so supported idle browsers, private task displays and graphical apps can resume with their memory intact. Managed sandbox services would reduce infrastructure operations, but Atlas would still own its task isolation, private Take over, action evidence and recovery; their documented desktop limits, additional data operator and active-use pricing do not justify a provider migration for this change.

**Status:** implemented behind per-machine opt-in and left off; the rollout is dropped by `docs/adr/2026-10-29-fast-wake-is-a-firecracker-trial-not-ec2-hibernation.md` (memory restore measured slower than a cold start). The spec, dependency-ordered tickets and implementation evidence are in `.scratch/ec2-hibernation/`.

This extends `docs/adr/2026-10-12-idle-sleep-closes-cloud-admission-before-ec2-stop.md`: retain its persisted admission hold and race protection, but distinguish memory-preserving idle sleep from ordinary close-and-save shutdown. It also extends `docs/adr/2026-10-10-a-cloud-computer-takes-its-release-from-the-server.md`: hibernation bypasses boot, so a trusted resume path must establish the required release before admitting work; no Profile-authorized installer or cloud-computer AWS credentials are introduced.

## Consequences

- Existing machines keep ordinary stop/start until a compatible replacement image, encrypted root capacity and per-machine hibernation configuration are accepted. New instances are required where launch-time hibernation was not enabled.
- Retained workload execution stays fenced through resume until current task permissions, Stops, deletion tombstones and private control are reconciled. Reopening HTTP admission alone is insufficient; old observations and action receipts expire across sleep.
- Explicit shutdown, maintenance, retirement and monthly Allowance enforcement retain their normal cleanup semantics. Active commands, capture and teaching do not become eligible for idle hibernation.
- Successful same-release recovery preserves supported running state. Cold fallback or required updates may lose unsaved memory; report that honestly and reconcile uncertain external effects before any retry.
- Encrypted disk backups, restoration and reversible migration remain independent of RAM snapshots. Local orchestration tests do not establish AWS acceptance or a wake-latency claim.
