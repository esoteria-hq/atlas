# External actions wait for exact review

Status: narrowed by `docs/adr/2026-10-15-requests-authorize-ordinary-work.md`. Supported
requested reversible edits now execute within scope; outbound communication, sharing and
protected effects retain exact action review. The original decision below is historical.

The rep chose an explicit action-card click as the commitment boundary, superseding direct execution of ordinary requested sends and edits. Requests authorize preparation; the reviewed Send, Apply, Pay or Launch commits the exact stored payload once, while private answers, research and preparation inside Atlas proceed directly. Review cards retain task direction, Stop and supersession fences, outcomes and uncertainty across restarts; scope checks for mixed computer tools distinguish navigation/preparation from external commits and default to review when their effect is unclear.

This supersedes the action policy in `docs/specs/2026-10-10-atlas-task-runtime.md`; existing protected sign-in and Link payment confirmation remain binding. The API supplies opaque prepare/execute callbacks through the registry, retaining the harness and approvals import boundaries.
