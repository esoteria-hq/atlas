## What and why

## Driven in the real app (verify-atlas)

<!-- Run `<run id>` and its flags; live model or scripted; each case with its evidence. Cases not
driven, with what they wait on. When no run can reach any of it, one line instead:
Nothing to drive: <what it waits on>
CI's `evidence` check reads this (CODING_STANDARDS.md, Definition of done, item 2). -->

## Before and after

<!-- A screen change: the lines `verify-atlas publish` printed, each screen on main beside the
same screen with the change; a recording only when pictures can't show it. When no screen looks
different, one line instead:
Nothing to show: <why> -->

## Definition of done (`CODING_STANDARDS.md`)

- [ ] Tested first
- [ ] Driven in the real app, or a `Nothing to drive:` reason
- [ ] Rebased on `origin/main`; CI green after the rebase (locally: `scripts/check python-static`
      and the tests of what changed)
- [ ] Docs match the code
- [ ] New words in `GLOSSARY.md`
- [ ] ADR for any hard-to-reverse decision
- [ ] Borrowed code credited
