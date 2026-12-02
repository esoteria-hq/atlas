# Inspect and collect existing work

Read a saved task and its input before explaining what it does. Preserve the original run ID
while polling. FAILED, ABORTED and TIMED-OUT are not success. Use only storage IDs returned by
the selected run or explicitly requested within the connected account.

Dataset pages return arrays; use the requested offset and actual count, noting total/header
metadata when available. Stop on an empty page or repeated continuation. Storage keys use an
exclusive continuation, not dataset offsets. Binary or oversized records need a separate artifact
transport; do not claim their full contents were read. Do not rerun a job to recover a missing page.
