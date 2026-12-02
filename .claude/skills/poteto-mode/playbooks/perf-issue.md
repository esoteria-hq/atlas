# Perf issue

**You own the measurement. Plan, review, verify the numbers.** Tie every fix to a measurement;
never read source in place of measuring.

1. **Capture a baseline** on the path the slowness shows on (a `verify-atlas` run, an engine
   trace, a benchmark script). Vet it, and every later number, with the `benchmark-checklist`
   skill.
2. **Ground the hypotheses** with `how` over the hot path. Don't claim a ceiling you haven't run.
   Try the performance mantras in order, cheapest first, and stop at the first that meets the
   target:
   1. Don't do it. Stop work whose result nothing uses.
   2. Do it, but don't do it again.
   3. Do it less.
   4. Do it later.
   5. Do it when they're not looking.
   6. Do it concurrently.
   7. Do it cheaper.
3. **Plan the fix from the measurement.** If it crosses a function boundary, run `architect`
   first. One change at a time, each measured before the next (**sequence-verifiable-units**).
4. **Measure after**, the same way as the baseline, and compare the raw results, not impressions.
   "Inconclusive" is not a pass: say so.
5. **Prove behaviour held** per poteto-mode's Proof in Atlas.
6. **Hand-off** (poteto-mode). The numbers go in the PR's Tests section.

**Reply:** the baseline, the number after, the change between them, and where the raw results
are.
