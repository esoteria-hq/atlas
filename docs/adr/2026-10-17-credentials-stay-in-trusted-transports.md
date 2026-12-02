# Credentials stay in trusted transports

OAuth/key-file readers, configured service secrets and the cloud-computer client register values
with a process-private matcher. Intended authenticated requests still receive the original value.
API/worker startup also registers existing private credential fields before replaying history,
so a fresh process protects credentials before using that provider again.
Model history/results, retained tool text and diagnostic logs receive scrubbed copies. Scrubbing
processes valid JSON as fields and values before serializing, so an escaped newline cannot make
a credential match consume a neighboring business fact. Sensitive credential fields stay masked.
This precedes shortening in common previews and provider-error details, so clipping cannot expose a
prefix of a value the engine held whole. Refused URLs never echo the offending address.

The matcher remembers the most recently observed 8,192 values of at least eight characters and
their common URL, JSON, hex and base64 representations. It rebuilds only when new values arrive.
Standalone base64 words are also checked after one decoding pass for a registered value, covering
reusable Basic `login:secret` payloads even without a header label. A complete recognizable Basic
header is scrubbed regardless of registration. Encoded words are masked whole before raw-value
replacement, so redaction does not leave recoverable fragments of that encoded word.
Very short/common strings and arbitrary encodings cannot be reliably identified from free text;
structured credential-field guards and transport isolation remain necessary. This is a disclosure
backstop, not permission, an arbitrary-program verifier or a substitute for outbound enforcement.
Profiles already run in separate engine processes; the matcher has no file, tool or wire API.

API/CLI startup installs log-record scrubbing before handlers, preserving an earlier factory.
Formatted messages and exception/stack text are scrubbed; raw exception tuples are removed from
records. Existing structured fields passed through a new logging sink require the same privacy
review; this change does not invent a safe generic payload logger.

Model-proposed tool arguments cannot repurpose a known transport credential, including decoded
JSON arguments. The engine refuses them before recording an executable task step or dispatching
the tool. A model reviewer cannot override that restriction. General sensitive work-data
transfers still require the separate outbound-enforcement tickets.

Chrome inherits a fixed runtime environment allowlist, including its task display and time zone.
It no longer inherits service credentials or arbitrary service variables. Native/terminal helpers
retain their existing clean environments, separate terminal user and filesystem namespaces.
Helper proxy/index environment settings must be public URLs; authenticated proxy/index URLs
are refused before spawning rather than forwarding their credentials to ordinary programs.
Private Take over, credential-field capture refusal and explicit site-account selection remain
the browser credential boundary. No credential handle or additional reviewer is introduced.
