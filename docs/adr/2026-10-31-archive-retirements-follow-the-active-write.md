# Archive retirements follow the active write

An active memory write and archive cleanup are separate atomic file writes. Before replacing or
retiring an archived fact, the writer puts the SHA-256 of the final active file in that archived
record's optional `after_write` field, after any new archived values are durable. Startup and the
next writer remove the old record only when the active file matches; otherwise they clear the
unfinished retirement and keep the fact. An unchanged active file commits an archive-only change
once its new archived values and retirement markers are durable.

The memory log is best effort and follows the active write, so it cannot recover a crash before
logging. Deleting the old archive first could lose the only copy on a failed active write.
Keeping recovery metadata in the existing archive avoids a second plaintext journal that Forget
would also have to purge; it stores no new fact text. Topic Forget resolves these retirements
before changing the active file, so it cannot erase the proof that an old value was superseded.
All of this happens under the existing shared writer lock. Older archive records need no change.
