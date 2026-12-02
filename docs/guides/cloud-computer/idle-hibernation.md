# Idle sleep and hibernation

Real use and the idle-sleep hold (`activity.py`, `/machine/prepare-sleep`, `/machine/resume`, `/machine/quiesce`), EC2 hibernation and cold restore, a fresh guard's start, and resume checks and their budget. Moved from `cloud_computer/AGENTS.md`.

- `activity.py` admits real use before awaits and persists the reversible idle-sleep hold. `idle_sleep_routes.py` owns `/machine/prepare-sleep` and `/machine/resume`: recheck active use, atomically close HTTP/Screen/dock admission, then save/close browsers without revoking Tasks. A request rejected by this hold returns 503 with `Atlas-Machine-State: sleeping` before dispatch. Resume preserves private Take over holds. Passive viewing stays idle. The broker alone releases abandoned preparation or a completed stop/start; unanswered preparation never authorizes idle stop. A repeated stop preparation on a hold already taken answers prepared once the browsers are saved, so a stop whose first preparation went unanswered finishes at the broker's next watch. `/machine/quiesce` remains the separate monthly execution fence/drain; its fence (`task-leases/ceiling-month`) lasts until the service next starts.

EC2 hibernation uses `machine_recovery.py` and the root `workload_keeper.py` cgroup controller.
`service.py` holds shared HTTP resources. `/machine/prepare-sleep` negotiates stop versus
hibernate explicitly; hibernate freezes retained processes instead of closing them. Required
root release verification and current engine authority precede thaw. A retained task adopts its current engine epoch even while waiting, without activating a lease. A stale lower epoch, Stop at the same/newer epoch, or deletion still refuses reconciliation; resuming an older Stop requires strictly newer current engine authority. Stop/deletion can record
revocations behind the hold; stale reconciliation cannot undo them. Screen connections/tickets,
DOM/native observations and parked receipts are invalidated; private Take over persists.
Repeated completed hibernation resume replies keep their operation identity until another sleep
is prepared. An ordinary resume explicitly acknowledges `released`; it cannot reuse an old receipt.
Ordinary shutdown still waits for GUI writers. `restore_data.py` applies a root-authored cold
restore plan once, before execution users start, with current tombstones and numeric-owner
migration. A symbolic link in a service folder refuses the restore; one in the CLI logins, which
commands write, is logged and left as it is, never followed. Capability is public at `/opt/cloud-computer/hibernation`; private configuration stays
private. See the EC2 lifecycle ADR and both infra READMEs. Only designated AWS acceptance can
establish real RAM/EBS/KMS behavior; the Linux conformance fence test uses a disposable marker.

`guard_start.py` fences and kills lost process registries before a fresh guard starts. Task
cgroups have browser/terminal children; the terminal's root pre-start drains its children before
changing writer generation. `native_idle.py` requires CPU/disk drain for eligible GUI apps;
terminal/file-manager sessions remain busy. `resume_gate.py` requests fresh chrony measurements
with a bounded step before verifying trusted time, and
persists a five-attempt failure budget with explicit root retry. Command wall deadlines expire
before thaw; trusted retained editor/Office apps keep their existing awake-runtime limit across
sleep. Cold restore journals desired numeric owners before applying them, preserving
idempotence even when source and destination UIDs overlap.

Root resume checks are bounded to five attempts per operation per kernel boot. Hibernation and
service restarts keep that budget; a cold boot earns one fresh bounded budget without changing
the operation, release/time verification, hold or task reconciliation. The root journal records
the trusted kernel boot ID; legacy journals transition once. See the cold-boot recovery-budget ADR.
