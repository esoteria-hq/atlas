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

## What it has taught (2026-12-22)

Wins, losses, ties for the second run named; judge Claude Fable 5.2.

| Compared | Model | Result |
|---|---|---|
| No skill, skill v2 | Sonnet 5.6 | 11, 0, 1 (p = .001) |
| No skill, skill v1 (seven briefs) | Opus 5.6 | 3, 2, 2 |
| No skill, skill v2 | Opus 5.6 | 6, 4, 2 |
| No skill, skill v3 | Opus 5.6 | 9, 1, 2 (p = .021) |
| v3, v3 with "Make visuals look better." in the ask | Opus 5.6 | 3, 5, 4 |
| v3, v3 asking for a quick first draft (two wordings) | both | 4, 13, 1 |
| **Held briefs: no skill, the skill as shipped** | Opus 5.6 | **6, 1, 1** |
| **Held briefs: no skill, the skill as shipped** | Sonnet 5.6 | **7, 1, 0** |

The held briefs together are 13 to 2 (p = .007). The skill costs time: the median held picture
took Sonnet 3 min 37 s ($0.33) with it and 1 min 17 s ($0.12) without, Opus 5 min 35 s ($0.86) and
3 min 37 s ($0.60).

- **A critic that is asked for faults always has some.** The first never said "ready", so drawings
  ran to eight rounds. It now names three faults at most, and the tool stops at three looks.
- **Rules can hold a strong model back.** v2's guide to lifelike pictures spelled out a method and
  lost Opus the portrait, the silk and the bottle it drew well alone. v3 says what the light and
  the cloth must do and leaves the method to it.
- **Thinking is where the idea comes from.** Most of the wait is Claude thinking before the first
  draft. Asking it to hurry saved 11 to 25% and lost the ideas: the fox under its own tail, one scarf round
  every bird.
- **Anthropic's own line for better visuals adds nothing here**, once the skill is loaded.
- **Faces stay the hardest.** The portrait is the one brief v3 lost.

The rounds before v3's quick-draft pair ran at medium effort on a scratch copy of this harness; from
there on everything ran here at high effort, which is what a chat on the user's plan runs at.
