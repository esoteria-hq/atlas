# Atlas shares bounded document reading

Every Atlas feature reads supported binary documents through `integrations.file_text` after its
source has authorized and downloaded the bytes. Existing cloud-computer document reads retain
task/epoch, selected projects and dispatch guards before extraction and line pagination. Word and PowerPoint use MarkItDown's explicit
stream converters; spreadsheets retain cached structured rows, and PDFs keep page-aware text
extraction. This preserves useful table and slide structure while keeping contact-list reading
and PDF budgets dependable. No converter plugins, remote fetching or model descriptions run.

Parsing runs in a disposable process rather than the long-lived engine, trading process startup
for released parsing memory and a killable deadline. Configured input, Office expansion and
serialized output limits apply; Linux also caps allocated data memory with RLIMIT_DATA. That cap
counts library and thread reservations too (OpenBLAS's per-core buffers, glibc's per-thread
arenas), so every program the engine starts has its per-core pools held to one size
(`paths.program_environment`, ESO-298) and the cap means the same on 2 cores as on 64. Other
platforms retain the byte, expansion, output and time bounds. Interactive fallback is explicitly
incomplete; the wiki records failed/incomplete extraction without replacing standing evidence.

File outcomes and paid reading parts use an extraction version independently of their content
fingerprint. Old Word/PowerPoint outcomes affected by richer conversion queue once, including
empty/names-no-one readings; exclusions remain settled. Existing budgets, first fill and the
rep's corrections stay effective. Incompatible checkpoints restart, compatible duplicates share
findings, and a versioned whole-window listing discovers newly supported legacy Excel. This
costs one bounded reread instead of permanently retaining the old reader's omissions.
