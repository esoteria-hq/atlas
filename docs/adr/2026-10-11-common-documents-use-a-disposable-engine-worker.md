# Common documents use a disposable engine worker

Common file creation should be available without waking the cloud computer or operating apps.
Run prepared document libraries in a bounded disposable engine worker, serialize it within the
Profile memory ceiling and kill its process group on Stop. Arbitrary skill code stays in cloud
tasks. Independent readback, office calculation, rendering and vision checks precede immutable
publication; retain their explicit outcomes and PDF previews with the existing Published file,
so missing checks never become a claim of verification and deleting a chat does not erase results.

A Profile file lock serializes serve and worker processes together. Lock waits remain cancellable.
Retained previews use immutable digest-qualified files; storage admission and their metadata
share the Published store's immediate write transaction, with cleanup on failure.
