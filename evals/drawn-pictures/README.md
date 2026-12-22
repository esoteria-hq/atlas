# Does Atlas draw a picture worth keeping?

On Claude with no image model, Atlas draws pictures in code: `GenerateImage` sends the chat to
`DrawPicture` and the `drawing-pictures` skill
(`docs/adr/2026-12-22-a-claude-atlas-draws-pictures-in-code.md`). This eval draws 50 briefs, worded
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
- **`cases.json` holds 26 `train` briefs to improve on and 24 `test` briefs**, written by someone
  who hadn't read the skill, 8 of them people and hands close up. Look at train pictures all you
  like. Never open a test picture or read a test brief while a change is being made, and run them
  once, on the version you mean to ship. A test brief that shaped the skill is train from then on,
  and new ones are written.
- **`judge.py`** shows two versions' pictures side by side, blind, in both orders, and counts a win
  only when both orders agree. Use it when marks move less than their own noise.
- **A picture the computer spoiled is not a bad picture.** On a machine with no graphics card a
  shader takes every core; a page that ran out of time says so in `steps.jsonl`. Leave it out.
- **The marks don't decide taste.** Look at the pictures.
- **A judge is told only what the drawer was told.** Where a brief names no shape the judges once
  read "shape 1:1", and marked down a portrait drawn tall.
- **`change.py`** draws a picture, sends the comments a user would pin on it, and measures which
  parts moved.

## What was tried on 2026-12-22

Share of pictures that pass all five marks, two pictures a brief, Opus 5.6 drawing.

| Change to the first skill | The 15 briefs it was tuned on | Verdict |
|---|---|---|
| None | 41% | |
| Claude sees its own drawing beside the critic's words | 50%, score unchanged | dropped |
| Up to eight looks in place of three (8 hard briefs) | 50%, with 60% at three looks | dropped |
| The critic also looks at each quarter close up | 57%, with 70% without | dropped |
| Three ideas put into words before one is drawn | 69%, then 70% when run again | carried on |
| A blind critic's five costliest faults as recipes | 67%, one picture a brief (62% on 26 briefs) | carried on |

**None of it showed on briefs the skill had never seen.**

| Exam | First skill | New skill | Blind pairs, new to first |
|---|---|---|---|
| 11 briefs | 36% | 41% | 10 to 8, 4 ties |
| 16 briefs, sealed | 28% | 31% | 10 to 14, 8 ties |
| 8 briefs, sealed, people and hands close up | 0% | 6% | 9 to 6, 1 tie |

**So the first skill stays**, with the words that have the model name each part of a picture. The
rule was set before the last exam: ship the new one if it won two pairs for each it lost. Its
recipes are in commit 55aaa2ded for whoever goes on from here; on people it was better made (56%
against 25%) and still wrong somewhere almost every time.

- A gain of 29 points on the briefs in view was worth 3 to 5 on new ones. Trust only the sealed set.
- On posters, cards, invitations, logos and explainers the first skill was already good, and there
  is little left there to win. What fails is a photograph, and people and hands close up: 1 of 32
  passed. Make says to connect an image model for those.
- Of 14 faults with words, 6 were a figure or name nobody gave, 6 were words crowding a line, and
  none was misspelled.
- **Against Gemini**, asked 11 of the briefs with no skill: the skill that ships won 8 blind pairs
  against its image model and lost the 3 that look like photographs (an office, a portrait, ramen);
  against Gemini drawing in code it won 7, lost 1 and tied 3. The judge was a Claude model.
- A picky critic who saw 44 pictures shuffled would have sent 16 as they were, 15 after one small
  repair, and redone 13: 9 and 7 of the 16 were the first skill's and the new one's.

## The other models, with the same skill

Eight of the briefs, drawn on 2026-12-22 by ChatGPT (GPT-6) and Gemini from the same skill, each
drawing seen and fixed at most twice. A Claude model judged the pairs blind, in both orders. Gemini
had drawn six when they were judged.

| Drawn by | Against Claude's drawing | Against Gemini's image model |
|---|---|---|
| ChatGPT | won 1, lost 7 | won 7, lost 1 |
| Gemini | won 1, lost 5 | won 5, lost 1 |

Gemini's beat ChatGPT's 3 times and tied 3. Everything asked for and every word was right in
ChatGPT's eight; they are cleaner than they are inventive. That is why every model draws and an image
model stays a choice (`docs/adr/2026-12-22-every-model-draws-pictures-in-code.md`). ChatGPT's own
image model wasn't compared.

## The judge was tested first

47 pictures with known answers: 13 with faults planted in them (a crooked eye, `$4.05` for `$4.50`,
`Habor`), five national-park posters by professionals, weak early drawings and good ones.

| Judge | Planted faults caught | Marks its three votes split on | Weak drawings it called well made |
|---|---|---|---|
| Opus 5.6 | 13 of 13 | 3 of 235 | 9% |
| Fable 5.2 | 13 of 13 | 8 of 235 | 18% |
| Sonnet 5.6 | 13 of 13 | 9 of 235 | 27% |

Opus is the steadiest and the hardest to please, so it marks; Fable judges the side by side.
