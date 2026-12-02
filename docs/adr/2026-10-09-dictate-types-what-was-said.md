# Dictate types what was said

A take's text is Deepgram's formatted transcript (`punctuate`, `smart_format`; filler sounds are
already left out), trimmed and typed, with no LLM pass in between. Old Atlas ran an LLM cleanup
on this path and removed it (old Atlas ADR-477): that one call cost more wall-clock than every
audio stage together, and the owner wanted "whatever is said should be written". The price is
that self-corrections ("no wait, Tuesday") and spoken commands ("new line") type literally. If
polish returns it is an opt-in setting that falls back to the raw transcript when it is slow or
fails, never the default.
