# Autonomous run

**You own the exit condition. Define done, then drive to it without stopping.** For one task the
developer leaves running ("run until done", "loop until X"). Taking changes to merged PRs is
full-send's; this playbook ends at its Hand-off.

1. **State the exit condition** as something a command can check, before the first attempt (the
   tests green, the reproduction passing, a number past its target).
2. **Pick how you wake up.** An event to watch (CI, a merge, a branch moving) gets a watcher under
   the Monitor tool, as full-send's `pr-wait` does, with a long `loop` heartbeat as the fallback.
   With no event, use the `loop` skill at an interval sized to when the result is worth checking
   again. Ending your turn without one stops the run, because nobody prompts you again.
3. **Each attempt** makes the smallest change the evidence justifies, checks it against the exit
   condition, and is committed if it moved closer; a change that didn't help is discarded. A
   change that "might help" is reverted, not left in. Check each unit before the next
   (**sequence-verifiable-units**).
4. **What you find on the way is yours** when it serves the goal: a broken skill, a related bug, a
   flaky test, tooling that fails. Fix it with poteto-mode on a branch of its own. Don't park
   reversible work for the developer. Bring them only an irreversible step, a product or
   preference call no experiment can settle, or a real dead end. Return to the exit condition
   after each side fix.
5. **Log every attempt** with the `show-me-your-work` skill: what changed and whether the exit
   condition moved.
6. **Stop when the exit condition is met.** A plateau is not a stop: change approach and push
   past it. Report a real dead end instead of spinning, and never loosen the condition to declare
   victory.
7. **Hand-off** (poteto-mode).

**Reply:** the exit condition, the attempts run, what landed, what was discarded, and where the
exit condition stands.
