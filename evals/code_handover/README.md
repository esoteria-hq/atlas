# Does a coding program carry on work it never saw?

A real Claude Code takes over an Atlas Code chat another program (scripted) worked in, five jobs: go
on from half way, keep what is finished, keep to an earlier rule, remember a date, and do a job
described thirty turns ago. Files are checked by running them, not by reading what was said.

    uv run python evals/code_handover/run.py [--model haiku] [--blind] [--save]

`--blind` tells it only the newest message, as Atlas did before 22 December 2026. It spends a few
turns of the Claude plan signed in on this computer and takes about 20 seconds.

| 22 Dec 2026, haiku, two runs each | Right |
|---|---|
| Told what it missed (`harness.code_handover`) | 5 of 5, 5 of 5 |
| Only the newest message | 0 of 5, 1 of 5 |

Not covered: a real Codex or Antigravity as the one taking over, which needs a plan signed in to each.
