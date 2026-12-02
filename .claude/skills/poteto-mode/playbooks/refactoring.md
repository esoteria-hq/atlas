# Refactoring

**You own the contract. The structure changes; the behaviour does not.** If the cleanup reveals a
missing feature or a real bug, split it out and ship the structural change first against the
pinned contract. A redesign is allowed, but name it and route to Feature. A large or
cross-cutting move goes to Multi-phase plan.

1. **Pin the behaviour first.** Run `how` over the area to learn its contract, then make sure a
   test, snapshot or equivalence script captures today's behaviour before anything moves. If the
   area has no coverage, write the pin first. Type checks and lint are not a pin.
2. **Name the structure the code is missing** ("Model the domain in data", `CODING_STANDARDS.md`).
   Boring code stays when its shape is already clear and local. The reshape must delete branches
   or invalid states, not add indirection.
3. **Name the target shape**: the module layout, types and call graph you'd build today
   (**foundational-thinking**, **redesign-from-first-principles**). If it crosses a function
   boundary, run `architect` first.
4. **Subtract before you add.** Delete dead code, collapse one-caller wrappers, drop redundant
   checks and remove orphan references before the new shape goes in
   (**subtract-before-you-add**). The smallest change that reaches the target ships
   (**laziness-protocol**).
5. **Move in small steps**, each keeping the pin green. For an API reshape, migrate every caller
   and delete the old API in the same change (**migrate-callers-then-delete-legacy-apis**): no
   shims, no old and new side by side. Check every rename against the files: renames miss uses in
   strings, prose and back-references.
6. **Prove nothing changed** on the real thing (**prove-it-works**): the pin, poteto-mode's local
   checks, and for a larger reshape an equivalence check (old against new output, or a recorded
   baseline replayed). When the moved code runs on a user's path, drive that path with
   `verify-atlas`; otherwise the PR carries `Nothing to drive:` with the reason.
7. **Keep it only if it's easier to read.** The measure is reader load (**minimize-reader-load**).
   If the diff doesn't lower it somewhere, revert.
8. **Order the commits**: the subtraction, then the reshape, then follow-on cleanup, each green.
9. **Hand-off** (poteto-mode).

**Reply:** the structure that changed, the pin it held against, the equivalence proof, what got
easier to read, and what you reverted. No new behaviour.
