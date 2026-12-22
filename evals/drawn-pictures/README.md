# Does Atlas draw a picture worth keeping?

On Claude with no image model, Atlas draws pictures in code: `GenerateImage` sends the chat to
`DrawPicture` and the `drawing-pictures` skill
(`docs/adr/2026-12-22-a-claude-atlas-draws-pictures-in-code.md`). This eval draws 26 briefs, worded
as users word them, through the engine's own `DrawPicture`, and marks each picture. Run it before
and after a change to the skill, the critic (`atlas/tools/drawn_picture_critic.txt`) or the looks.

```
export CHROMIUM=<a Chromium or Chrome program>
PYTHONPATH=. uv run python evals/drawn-pictures/suite.py before --skill <the old folder>
PYTHONPATH=. uv run python evals/drawn-pictures/suite.py after
PYTHONPATH=. uv run python evals/drawn-pictures/judge.py before after --set train
```

`suite.py` copies the version's skill and cases into a plugin of their own and runs `claude plugin
eval` on it, on the developer's own Claude plan. The stand-ins: this computer's Chromium draws the
page where a user's desktop app would (`render.mjs`: the same sealed policy, typefaces and size),
and the side look goes through `claude` too. Pictures, pages, looks and reports land in
`.evals/drawn-pictures/<version>/`.

- **Five marks, each a pass or a fail** (`suite.graders`): what was *asked* is there; the *words*
  are right and nothing is invented; the drawing is *sound*; it is *made* as a professional would;
  somebody *chose* an idea. The number to move is the share of pictures that pass all five.
- **`cases.json` is split by lot:** 15 `train` briefs to improve on, 11 `test` briefs. Look at
  train pictures all you like. Never open a test picture while a change is still being made, and
  run them once, on the version you mean to ship. A test brief that shaped the skill is train.
- **`judge.py`** shows two versions' pictures side by side, blind, in both orders, and counts a win
  only when both orders agree. Use it when marks move less than their own noise.
- **A picture the computer spoiled is not a bad picture.** On a machine with no graphics card a
  shader takes every core; a page that ran out of time says so in `steps.jsonl`. Leave it out.
- **The marks don't decide taste.** Look at the pictures.

## The judge was tested first

47 pictures with known answers: 13 with faults planted in them (a crooked eye, `$4.05` for `$4.50`,
`Habor`), five national-park posters by professionals, weak early drawings and good ones.

| Judge | Planted faults caught | Marks its three votes split on | Weak drawings it called well made |
|---|---|---|---|
| Opus 5.6 | 13 of 13 | 3 of 235 | 9% |
| Fable 5.2 | 13 of 13 | 8 of 235 | 18% |
| Sonnet 5.6 | 13 of 13 | 9 of 235 | 27% |

Opus is the steadiest and the hardest to please, so it marks; Fable judges the side by side.
