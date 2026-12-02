# Browser history compaction requires matched workflow evidence

Repeated page snapshots increase model context, but editing an earlier prefix can reduce cache
reuse and removing facts can damage completion. Browser-specific compaction therefore starts as
an opt-in `token_trials.browser_history_compaction` experiment, off by default. The session's
frozen prompt version determines participation; a mid-run config change cannot silently switch
its projection. Default adoption requires matching live completion, evidence, calls, tokens,
full-task cost/duration and prefix-cache measurements. Smaller context alone is insufficient.

`browser_history.py` removes only large older page snapshot text from copied model messages.
At least two recent qualifying observations stay whole, and earlier snapshots change in batches
of four to make prefix effects measurable. Every other outcome field survives, including input,
control, modal, files, download uncertainty, source URL and saved-page links. Pending/unknown
dialogs, explicit uncertainty/errors, non-page browser records and exact recorded outputs are
preserved. Historical snapshots no longer carry action references or page fingerprints.

Before shortening, the existing immutable saved-results store retains the original result and
its engine source references. Stored/display/search history is unchanged. Model output marks the
observation historical and gives its reread path; the normal evidence envelope retains the
original concrete tool/call identity. Source references remain evidence, never authority.
Existing current-node checks still enforce action identity independently of model history.

General pruning reuses the same browser outcome projection in participating sessions instead
of replacing browser results with a generic line. Protected/non-page browser results stay whole
for the ordinary summarizer. Existing general compression, retained sources and rereading remain
available. `loop_history.py` uses the current conversation-notes history and transient pictures before
projecting model-only browser results. Stored notes and authority context remain unchanged.
