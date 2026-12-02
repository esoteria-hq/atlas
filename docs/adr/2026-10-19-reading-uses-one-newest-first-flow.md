# Reading uses one newest-first flow with bounded concurrency

The rep chose one first-read flow per source: process recent batches into useful records, then move backwards through older batches. Independent items within a batch may overlap, but Atlas does not add a second live-mail lane or another recent-mail cursor. This keeps progress, retries and source coverage understandable while improving first-use latency; mail arriving during historical reading follows the source's retained change marker in the subsequent delta read.

Daily LLM wiki checks remain daily. The engine that owns the Mac connection also reconciles due work and retries while connected, so a due check no longer depends on another activity event. Putting that check in the separate worker cannot reach the Mac's line; instant file watching would add machinery the rep explicitly deferred. Concurrency shares each reader's existing spending allowance and preserves durable per-item progress.

Automatic saving of evidence learned during tasks or routines, additional CRM columns, and a Wiki screen remain outside this change. The accepted scope and tests are recorded in the reading-improvements specification.
