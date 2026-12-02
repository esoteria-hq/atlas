# Cold boots get a bounded release-check budget

Status: Accepted.

An exhausted release check must stay held during memory resume and service restarts. The same
sleep identity also survives an ordinary restart so current task authority can be reconciled.
Keying attempts only by that identity stranded a corrected release after a cold boot: the old
failed journal prevented root from checking it.

Root keys its five-attempt budget by operation identity and the kernel boot ID. Hibernation
keeps the boot ID, while an ordinary cold boot gets one fresh bounded budget. A legacy journal
without a boot ID transitions once. Root remains the only writer; explicit operator --retry
remains available. No operation identity, release/time check, admission hold or reconciliation
is bypassed. A cold boot does not promise to recover unsaved RAM.

Installed root-CLI conformance exhausts the same-boot budget, checks old/legacy boot transitions
and confirms the hold/release marker remain unchanged. The test uses a synthetic root journal,
with the resume timer stopped or its filesystem isolated in a mount namespace.
