# Idle task tabs are frozen

A task keeps its browser (tabs, pages, sign-ins) between turns so it can carry on where it
left off. Those pages kept running while nobody used them: on the local cloud computer two idle
tabs on marketing sites (hex.tech, clickhouse.com) held Chrome at about four CPU cores, and the
2-vCPU test machine sat at 50–93% CPU with no task running when its service stopped answering
(2026-10-20). Idle pages cost money in unlimited-credit mode and can starve the service on a
small machine.

A task browser that nothing has used for 30 seconds (no request, no turn held, the rep not in
control, and no Screen capture or teaching running) has all its tabs frozen with Chrome's page
lifecycle (`Page.setWebLifecycleState`). Frozen, the same two tabs cost about 2% of one core.
Any use that is not passive viewing thaws them first: an action, a parked page's send, Take
over. A thawed page otherwise runs as if hidden (timers once a second, nothing drawn) even in
front, so its window is minimized and restored. Passive Screen viewing shows the last frame
and does not thaw, as it does not wake the machine.

Freezing is best effort per tab and bounded; a tab that fails to freeze keeps running as
before. Hibernation's cgroup freezing is separate and unchanged.
</content>
</invoke>
