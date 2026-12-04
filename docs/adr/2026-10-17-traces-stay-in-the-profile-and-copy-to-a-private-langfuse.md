# Traces stay in the profile and copy to a private Langfuse

Status: accepted. Amends `docs/adr/2026-10-09-ec2-server-mode-one-rep-per-profile.md`. Amended by <!-- allow-word: rep -->
`docs/adr/2026-11-05-atlas-own-finished-work-goes-after-30-days.md`: a session Atlas started itself
goes 30 days after its work ended, its Trace with it, unless something still shown uses it; the
user's chats keep this rule. Amended 2026-11-16: the machine has a public address, used only to
go out (the account has no NAT gateway, and it needs Docker's images and Session Manager); its
security group lets in only the server, so "no public address" below reads "nothing reaches it
from the internet".
Amended 2026-12-03 by
`docs/adr/2026-12-03-a-self-hosted-atlas-copies-traces-only-to-the-users-own-langfuse.md`: a
self-hosted Atlas copies Traces only to the user's own Langfuse, off until they set it up; the
Langfuse of Esoteria's below is no longer where a copy goes.

Atlas could not show what a run actually sent and received: the Task note is rebuilt on every
call and never stored, and prompt rebuilds, narrowing, compression, pruning and migrations
rewrite a session in place. So every run now writes a Trace into the rep's own profile database:
each model call exactly as sent and received and each tool call exactly as the model saw it, with
secrets scrubbed and nothing else masked. That copy is the master; a Rerun reads it, and it goes
when its session does. A copy of each finished Trace then goes over OpenTelemetry to one Langfuse
we run ourselves, on its own Esoteria machine with no public address, so Admins can browse,
filter by rep, mark and test runs. Until now a rep's content sat only inside their profile (and
with OpenAI for each call); it now also sits on that machine, which only Admins can open, so the
rule "only the rep and Admins read a profile" still holds for who reads, not for where it lies.
Traces never go to another company's servers. Pictures and Compose screenshots are recorded only
as their size and fingerprint, since they are never stored anywhere else either.

## Considered Options

- LangSmith Cloud: rejected. Every rep's mail, CRM and calendar would sit with LangChain; keeping
  it on our machines needs its Enterprise plan; it is priced per trace, and Atlas does not use
  LangChain.
- Our own store and command-line reader only, as old Atlas had: rejected. Old Atlas recorded well
  but never built the reading and judging (its saved histories were never read back, its golden
  eval was deleted unrun). Langfuse gives browsing, per-rep views, marks, test sets and a
  playground under MIT.
- Only numbers and names leave the profile, content stays: rejected. Seeing what Atlas read and
  wrote, per rep, is the point; without it an Admin is back to reading databases on the server.
- Arize Phoenix: rejected for now. Lighter to run, but weaker at one rep's runs and chats, and
  Hermes already ships a Langfuse plugin to follow. OpenTelemetry keeps the swap open.

## Consequences

- No run slows or fails for tracing: the copy waits in a queue while Langfuse is away.
- Langfuse's own retention policies are paid, so our job deletes its copies after 90 days, and a
  deleted session's Trace (and any test item made from it) is deleted there too.
- A Rerun of a call that carried a picture cannot be exact.

Whole-run replay preserves the complete recorded authority contract, including an accepted
routine's mandate, continuation limits, accepted quote and request context. A versioned snapshot
restores this trust only inside a context scoped to the exact throwaway database and replay task;
it resets on completion, failure and cancellation. The harness requires the same recorded-answer
callback that admitted the scope before it can execute that task, so this trust cannot authorize
live tools. Automatic named-file publication is disabled for recorded-answer replay as well.
This preserves the original trust without fabricating live routine cards or promoting routine
instructions into the user's directions. A fresh replay task reads the recorded visible history,
including answers and prior tool results when replaying a resumed run. Older snapshots without
the complete authority contract are refused for whole-run replay; single-call replay still reads
the original request. No production task authority or import boundary changes.
