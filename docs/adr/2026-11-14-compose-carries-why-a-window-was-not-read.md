# Compose carries why a window was not read

A private window and a failed screenshot mean different things: Atlas must say it did not look
at the former. Compose carries `unseen: private | never_look | null`, keeping only the app name
for a refusal. The native helper decides before collecting context, the desktop strips any
context paired with a refusal, and the engine strips it again before preparing a picture or
starting a task. The engine owns the password and sign-in blocklist and generates the desktop's
copy; a client that omits the new field still meets that list. This additive field preserves
older clients while keeping V5's future capture-completion fields out of V12.

A refused follow-up replaces the preceding capture. A successful earlier public capture must
not be described as the private window now in front. The existing secure-input probe also
reports Screen Recording permission, so key-down needs no extra helper request. Onboarding
owns lapse notices, including capture-reported denial overriding a cached allowed preflight;
a successful capture or a fresh permission read can establish restoration. Repeated notices
remain quiet until restoration or a different permission is lost, and Not now keeps its meaning.
