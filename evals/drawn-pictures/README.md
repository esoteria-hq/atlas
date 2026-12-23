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
- **A person's blind picks decide what ships; `judge.py` says what to show them.** Between two
  drawings by one model it picked what the person did only 21 times of 36 ("A richer guide", below).
  It sets two versions' pictures side by side, blind, and scores each of 14 qualities on its own, 0
  to 10 with what a 2, a 5 and an 8 look like written down (`qualities.py`): detail, texture, light,
  depth, realism, anatomy, finish, colour, composition and life, with the request left out; then
  what was asked, true words, type and the idea. The judge sees each picture whole and its four
  quarters close up (`eyes.py`), in both orders, and says how many of 100 people would pick each.
  The five marks only say whether something is broken.
- **`people.py` holds the judge to real people** before anyone trusts it: a new judge model or
  wording must pick what they picked.
- **A picture the computer spoiled is not a bad picture.** On a machine with no graphics card a
  shader takes every core; a page that ran out of time says so in `steps.jsonl`. Leave it out.
- **Look at the pictures.** Where a number and a glance disagree, doubt the number.
- **A judge is told only what the drawer was told.** Where a brief names no shape the judges once
  read "shape 1:1", and marked down a portrait drawn tall.
- **`change.py`** draws a picture, sends the comments a user would pin on it, and measures which
  parts moved.

## The judge and people, 2026-12-23

160 pairs that people clearly agreed on, 80 drawn as SVG and 80 made by image models. The judge was
settled on half and asked the other half once.

| Judge | Half it was settled on | The exam: 78 pairs |
|---|---|---|
| **One quality at a time (Opus 5.6)** | 80% | **79%** (69 to 87) |
| The first judge (Fable 5.2) | 74% | 74% (64 to 83) |
| HPS v2.1, trained on people's choices | 77% | 78% |
| PickScore, trained on people's choices | 67% | 71% |

- **On ordinary pairs the first judge was nearly as good**: five points on 78 pairs can be luck. It
  failed on drawings against image models, which these votes don't hold: it called ChatGPT's level,
  4 to 3, where HPS and PickScore chose the image model 8 times of 8 and this judge 7.
- 24 good pictures with one thing spoiled (texture, light, colour, finish, framing, detail): this
  judge chose the good one every time, and in 20 the spoiled quality was among the three that fell
  most. It is weakest on light.
- HPS is a second opinion from outside the Claude family: `xswu/HPSv2` on Hugging Face, read with
  open_clip on this computer. Atlas doesn't ship it.

## Drawings against image models

Eight train briefs, one picture each. What each averages, out of 10:

| | Claude's drawings | ChatGPT's image model |
|---|---|---|
| Realism, finish, anatomy | 4.4, 5.4, 5.0 | 7.4, 7.9, 7.4 |
| Texture, detail, depth | 4.2, 5.6, 5.1 | 6.5, 7.0, 6.4 |
| Nothing made up, type, idea | 8.8, 8.0, 7.3 | 5.5, 6.2, 4.1 |

People would pick the image model's on 6 of 8, and Gemini's on 5 of 8 (HPS: 8 and 6). So an image
model makes the picture where there is one, and Atlas gives it the idea and the exact words
(`docs/adr/2026-12-23-an-image-model-makes-the-picture-where-there-is-one.md`). ChatGPT and Gemini
drawing in code with the same skill lose to both image models too (HPS: 0 and 1 of 8 each).

**What the brief changes.** The same eight requests, made by ChatGPT's image model from the bare
words and from Atlas's art director's brief: level on looks (4 to 3, 1 tie), while true words went
from 4.5 to 9.0 and the idea from 3.6 to 7.9. Looked at by eye, 5 of the 8 had made-up words or
facts before and none after. Its two clearest losses were pictures whose subject came out smaller
or plainer.

## A richer guide, 2026-12-23: not shipped

Two rewrites of the drawing guide aimed at what image models do better: texture, detail and light.
Each was drawn once on briefs it had never seen, beside the shipped guide, and the person who asked
for this work picked blind. The rule for the second, 8 of 12, was set before the picks.

| Rewrite | The person's picks | This judge | HPS |
|---|---|---|---|
| Rich all over, 24 briefs | 13 new, 11 old | 19 new, 2 old, 3 ties | 13 new, 11 old |
| Rich in one big subject, the rest quiet, 12 briefs | **7 new, 5 old**; 8 were needed | 10 new, 1 old, 1 tie | 8 new, 4 old |

**So the first guide stays.** Together that is 20 of 36, which luck alone would often give. The
second rewrite also cost more: 11 minutes a picture against 7 at the median, and $1.31 against
$0.96. It was sound less often, 33% against 58%, though an idea was chosen more often, 58% against
33%.

- **The judges can't settle this kind of choice.** The person's pick was this judge's in 21 of 36
  and HPS's in 19, where a coin gets 18. This judge likes added texture and detail more than the
  person did: use it to find faults and to compare a drawing with an image model's picture.
- Over both rounds the richer pictures were kept in scenes (3 of 3) and explainers (4 of 5), and
  least with people (5 of 14). The counts are small: a lead for whoever goes on, not a finding.
- The first rewrite lost where its subject shrank among added props or the one big thing stopped
  being the biggest. The second mostly mended that, by eye, and still wasn't clearly better.
- Three rewrites have now failed on new briefs. The next gain isn't in this guide's wording: what
  moved the picture most was who makes it.

## What was tried on 2026-12-22, by the first judge

**That judge had the wrong question**, so read these numbers as history. It gave one verdict on a
pair, weighed the words and the idea first, and was told that more detail is no better. The skill
was tuned to it, and learned to say "fewer elements" and "not another texture". Shown the same
pictures, the person who asked for all this called the image models' far superior.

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
- A picky critic who saw 44 pictures shuffled would have sent 16 as they were, 15 after one small
  repair, and redone 13: 9 and 7 of the 16 were the first skill's and the new one's.

## The five marks were tested first

47 pictures with known answers: 13 with faults planted in them (a crooked eye, `$4.05` for `$4.50`,
`Habor`), five national-park posters by professionals, weak early drawings and good ones.

| Judge | Planted faults caught | Marks its three votes split on | Weak drawings it called well made |
|---|---|---|---|
| Opus 5.6 | 13 of 13 | 3 of 235 | 9% |
| Fable 5.2 | 13 of 13 | 8 of 235 | 18% |
| Sonnet 5.6 | 13 of 13 | 9 of 235 | 27% |

Opus is the steadiest and the hardest to please, so it marks.
