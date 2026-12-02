# Trace forensics

**You own the diagnosis from the capture.** Unlike Runtime forensics, the capture already exists:
a CPU profile (`.cpuprofile`, a `py-spy` or speedscope file), a performance trace (`.json`,
`.json.gz`), a heap snapshot, a macOS `sample` or spindump, a Langfuse trace, a CI log. It is a
fixed dataset: read it, don't run it again.

1. **Name the format and load it** with a tool that reads it: DevTools or a trace parser for
   profiles and traces, a text editor for a spindump or `sample`, heap tooling for a snapshot.
   Parse a large capture in a subagent (**guard-the-context-window**) and keep the reduced finding
   here.
2. **Turn it into something you can query.** Load the trace or snapshot into sqlite, one row per
   sample, frame or node, before you read it.
3. **Narrow to the cause.** Query for the frames holding the most time and walk the call tree to
   the hot path. For a leak, follow the chain from the leaked object to what holds it. For a
   spindump, find the thread busy on the CPU or blocked, and what it waits on.
4. **Map it to the source:** file, function and line, from the capture's own symbols. A frame with
   no source is not yet a diagnosis: resolve its symbols, or say plainly the capture doesn't carry
   them.
5. **Confirm with a pair if you have one:** compare the before and after captures. Without a pair,
   call the finding the strongest hypothesis the capture supports, not a confirmed cause.
6. **Hand back a cited diagnosis,** no fix unless asked; a fix goes to Bug fix or Perf issue. The
   throughput checkpoint stays one line: `throughput checkpoint: n/a, read-only forensics`.

**Reply:** the capture and its format, the reduced finding, the source location, the capture's
path, and whether a paired capture confirmed it.
