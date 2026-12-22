# Does Atlas draw a picture worth keeping?

On Claude with no image model, Atlas draws pictures in code: `GenerateImage` sends the chat to
`DrawPicture` and the `drawing-pictures` skill
(`docs/adr/2026-12-22-a-claude-atlas-draws-pictures-in-code.md`). This eval draws twenty briefs as a
Make chat would, through the engine's own `DrawPicture`, then has a model that drew none of them
choose between two runs, blind. Run it before and after a change to the skill, the critic
(`atlas/tools/drawn_picture_critic.txt`) or the look count.

```
export CHROMIUM=<a Chromium or Chrome program>
PYTHONPATH=. uv run python evals/drawn-pictures/draw.py before --model claude-sonnet-5-6 --no-skill
PYTHONPATH=. uv run python evals/drawn-pictures/draw.py after --model claude-sonnet-5-6
PYTHONPATH=. uv run python evals/drawn-pictures/judge.py before after
```

It runs on the developer's own Claude Code sign-in (`claude -p` with no settings, memory or tools of
theirs loaded), so it spends their plan. The stand-ins: this computer's Chromium draws the page
where a user's desktop app would (`render.mjs`, the same sealed policy, typefaces and size), and
the side look goes through `claude` too. Pictures, pages and every look land in
`.evals/drawn-pictures/<run>/`; verdicts, times and costs in `results/`.

- `briefs.json`: twelve `practice` briefs to improve the skill on, and eight `held` ones, drawn
  only to check a finished change. Once a held brief has shaped the skill it is practice: write a
  new one.
- `judge.py`: each pair goes to the judge twice, once in each order, and is a win only when both
  agree. It prints the sign test, because twelve pairs split 7 to 5 say nothing.
- **Look at the sheet it makes.** The judge catches faults and says why; it does not decide taste,
  and it has preferred work the developers threw away.

What the first rounds taught is in `results/README.md`.
