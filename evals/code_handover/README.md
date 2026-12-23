# Does a coding program carry on work it never saw?

A real Claude Code takes over an Atlas Code chat another program (scripted) worked in, seven jobs: go
on from half way, keep what is finished, keep to an earlier rule, remember a date, do a job
described thirty turns ago, and find what its shortened record leaves out: a detail from the middle
of a long chat, and what a command printed. Files are checked by running them, and the last two and
the date by the one fact asked for.

    uv run python evals/code_handover/run.py [--model haiku] [--blind | --no-file] [--save]

`--blind` tells it only the newest message, as Atlas did before 22 December 2026. `--no-file` gives it
the record without the file that holds the whole of it. It spends a few turns of the Claude plan
signed in on this computer and takes about 20 seconds.

| 22 Dec 2026, haiku, two runs each | Right |
|---|---|
| Told what it missed (`harness.code_handover`) | 5 of 5, 5 of 5 |
| Only the newest message | 0 of 5, 1 of 5 |

| 23 Dec 2026, haiku, two runs each | Right |
|---|---|
| Told what it missed, with the whole record in a file | 7 of 7, 7 of 7 |
| The same record with no file (`--no-file`) | 5 of 7, 5 of 7: the last two both times |

Not covered: a real Codex or Antigravity as the one taking over, which needs a plan signed in to each.
