# Runtime forensics

**You own the diagnosis. Measure the live process; don't theorize from the code.** The result is a
cited diagnosis, not a fix.

1. **Capture the live signal** where the symptom shows, on a `verify-atlas` run or the process the
   developer points at:
   - the engine stuck or spinning: a stack dump of every thread (`uvx py-spy dump --pid <pid>`,
     with `sudo` on macOS), or a sampled profile (`py-spy record`);
   - the engine's memory growing: snapshots over time (`tracemalloc` through a debug hook, or
     `memray` on a throwaway run);
   - the desktop slow, frozen or leaking: a CPU profile, heap snapshot or performance trace over
     the run's DevTools port (`verify-atlas` prints it);
   - an agent run that loops or stalls: its Langfuse trace and the engine log for that run.

   A real capture, not a guess.
2. **Reduce it to the cause:** the function on the hot path, the chain holding a leaked object, the
   loop firing with no input. Parse a large capture in a subagent (**guard-the-context-window**)
   and keep only the reduced finding here.
3. **Prove the mechanism before believing it.** Test the hypothesis cheaply on the running thing:
   evaluate code in the desktop over DevTools, or add a log line or an `rpc` read to a throwaway
   `verify-atlas` run and watch it fire.
4. **Map it back to the source:** file, function, the line that allocates or schedules.
5. The throughput checkpoint stays one line: `throughput checkpoint: n/a, read-only forensics`.

**Reply:** the signal captured, the reduced finding, how you proved the mechanism, the source
location and the capture's path. No fix unless asked; once the cause is known, a fix goes to Bug
fix or Perf issue.
