# Hillclimb

**You own the metric and the experiment's integrity. Supervise and review; subagents make the
attempts.** For steady improvement of one measured thing against a target (CI time, a test file's
run time, a page's load time, an eval score). A one-off fix is Bug fix or Perf issue; this is the
loop.

One change, one measurement, kept or reverted. Never stack untested changes, and never claim a win
from reading code (**prove-it-works**).

1. **Ground the workload, then fix the metric.** Run `how` over the target and name what can move
   the result (data size, history, state, concurrency). Pick a case that shows the developer's
   complaint; if none does, fix the reproduction before climbing. Then fix one metric, the
   direction that counts as better, and a stop rule that pairs a target with a floor on attempts,
   so a lucky early win can't end the run ("at least 30% better than the baseline and at least ten
   attempts"). Use the developer's numbers when given.
2. **Build the measurement, prove it can tell cases apart, then freeze it** (**build-the-lever**).
   Run contrasting workloads and confirm the target case shows the problem while easier cases
   separate as expected; if they don't, change the workload or the metric. Vet it with the
   `benchmark-checklist` skill and make it print its error count and how much work it did. Once
   frozen, one repeatable command prints the metric, sampled enough to clear the noise (the median
   of several runs). Record the baseline and a green run of the regression gate (the tests and
   `verify-atlas` cases that must keep passing) before any change.
3. **Open the decision log** with the `show-me-your-work` skill, one row per attempt: id,
   hypothesis, change, before, after, change in the metric, tests, kept or reverted, note. Read it
   before each attempt.
4. **Ground each hypothesis in step 1's model**, so it names a mechanism ("load the Rolodex index
   after the first page paints, because it blocks it"), not "try caching something". For speed,
   order hypotheses by Perf issue's step 2 list, cheapest first; take only its order, not its stop
   rule.
5. **Loop, one hypothesis per attempt:**
   - Hand the change to a subagent with a tight scope (poteto-mode's Subagents) and review its
     diff rather than typing it (**guard-the-context-window**). Several independent hypotheses can
     run side by side, each in its own worktree, within the Mac's capacity (`list.md`, Capacity).
   - Measure before and after with the frozen measurement, and run the regression gate.
   - Keep the change only when the metric moves past the noise and the gate stays green; otherwise
     revert it in full. A tweak that "might help" isn't kept.
   - One commit per kept change, staging only its files (`git add <files>`, never `-A`). Log the
     row either way.

   Each attempt ends in a check before the next begins (**sequence-verifiable-units**). For a run
   nobody watches, take only the wake-up from the Autonomous run playbook, not its stop rule.
6. **Push past the first plateau.** After several reverts in a row, change category, combine near
   misses, re-read the code, or try something bolder before calling the hill climbed. Correctness
   and simplicity outrank the number: revert a win that breaks behaviour, and keep a
   simplification that holds the number (**laziness-protocol**).
7. **Stop when the stop rule is met,** or when the remaining ideas cost more than they'd gain.
   Don't loosen the rule to meet it, and don't quit while cheap untried hypotheses remain. Stuck:
   say so instead of spinning.
8. **Hand-off** (poteto-mode), the kept commits in the order they landed.

**Reply:** the metric and target, baseline to final with the percent change, attempts run (kept
and reverted), each kept change in one line, the decision log's path, and the best idea you'd try
next.
