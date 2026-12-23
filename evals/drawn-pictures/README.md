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
  and new ones are written. These 24 are spent: write new ones for the next exam.
- **A change must win on HPS and lose on none of the others** ("Which judge to believe", below).
  `judge.py` sets two versions' pictures side by side, blind, and scores each of 14 qualities on its
  own, 0 to 10 with what a 2, a 5 and an 8 look like written down (`qualities.py`): detail, texture,
  light, depth, realism, anatomy, finish, colour, composition and life, with the request left out;
  then what was asked, true words, type and the idea. It sees each picture whole and its four
  quarters close up (`eyes.py`), in both orders. It says why; it is too fond of texture to say
  which. `keep.py` asks three models which picture they would keep, shown what a user is shown.
- **Write the rule for shipping down before the pictures are judged**, on at least 24 briefs nobody
  has read. Five wins in a row on practice briefs have turned into 8 of 14.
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

## Which judge to believe, 2026-12-23

The person who asked for this work picked blind between two drawings, both Claude's, 36 times. No
judge can say which one they would pick: the best agree 21 times, where a coin gets 18. Over a whole
set it is another matter, and that is what a version is chosen on:

| | Their picks | HPS | `keep.py`, most of three | `judge.py` |
|---|---|---|---|---|
| First rewrite over the shipped guide, 24 pairs | 13 | 13 | 8 | 19, 3 ties |
| Second rewrite over it, 12 pairs | 7 | 8 | 7 | 10, 1 tie |
| ChatGPT's image model over drawings, 8 pairs | "far superior" | 8 | 5 | 6 |
| A good picture over the same one spoiled, 24 | | | 24 | 24 |

- **HPS is the number to move**: it is the only one that sided with the person all three times.
- `keep.py` finds what is odd, stiff or creepy, and says no to a change `judge.py` is taken with. It
  is too kind to a clever drawing beside an image model's picture.
- Of `judge.py`'s qualities only realism and anatomy went with the person's picks at all.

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

## An image model for someone who has only Claude, 2026-12-23

Five ideas for better drawings failed (below), so the next gain has to come from who makes the
picture. The eight briefs, each picture beside today's drawing:

| Who makes it | From | HPS prefers it | Most keep judges keep it | `judge.py` | Public votes |
|---|---|---|---|---|---|
| ChatGPT's GPT Image 2 | the user's words | 8 of 8 | 5 of 8 | 6 to 2 | 1199 |
| Gemini's image model | the user's words | 6 of 8 | 3 of 8 | 5 to 3 | 1170 |
| Z-Image Turbo, an open model | the user's words | 6 of 8 | 1 of 8 | 3 to 4, 1 tie | 934 |
| ChatGPT's GPT Image 2 | Atlas's brief | 4 of 8 | 3 of 8 | 7 to 1 | |
| Z-Image Turbo, an open model | Atlas's brief | 3 of 8 | 2 of 8 | 3 to 5 | |

Public votes are Artificial Analysis's text-to-image board, read that day; Gemini's is for Nano
Banana 2.1, which may not be the model that made these. The rule for an open model, written before
its pictures were looked at: 6 of 8 on HPS from the user's words, 4 of 8 kept, and `judge.py` not
against it. **Z-Image Turbo misses it.** It is good at photographs, where `judge.py` chose it 3
times of 3 from the brief, and wrong with words: "Focaccia with Fak" at 19 for figs at 9, "guesing",
"Contondo".

- **FLUX.2 klein 4B can't spell.** From Atlas's brief it wrote "stoppsd gussding", "Foccachia" and
  "Tranning"; HPS and all three keep judges chose the drawing on all three pictures with words. On
  the one picture made both ways, its 4-bit copy drew the same thing and misspelled it too.
  Cloudflare gives about 95 of its pictures a day free, which this rules out.
- **HPS can't read, so never let it stand alone on a picture with words.** It gave Z-Image's quote
  card one of its widest wins (+6.0), with the quote printed across a stranger's face.
- **HPS marks down Atlas's brief, mostly for not being the user's words.** It prefers ChatGPT's
  pictures from the bare words on 8 of 8 when asked about the request, and on 7 of 8 when asked only
  about "a picture", by a third of the margin. So about two thirds of its preference is for a
  literal reading and a third is for the looks. Compare like with like.
- **The brief stays.** Most keep judges split 4 to 4 between those pictures, and the bare words
  brought made-up names, faces or facts in 5 of 8 where the brief brought none. A lighter brief was
  tried too: the user's words first, then the exact text and nothing invented. The rule, written
  before looking: HPS over the full brief on 6 of 8 asked both ways, and most keep judges on 4 of 8.
  HPS chose it on 7 of 8 both ways and the keep judges on 2 of 8. HPS's widest win (+12) was an
  office with a man on a screen, for a request that said nobody. Z-Image made both, the lighter ones
  with its 4-bit copy and the full brief's at full precision.
- `open_model.py` makes the pictures again with the 4-bit copies a 16 GB computer runs. The Z-Image
  pictures above came from the full-precision model; the one portrait made both ways is as good at 4
  bits. No open model was timed on a real Mac or PC.

## What was tried on 2026-12-23: nothing shipped

**Two rewrites of the guide** aimed at what image models do better: texture, detail and light. Each
was drawn once on briefs it had never seen, beside the shipped guide, and the person who asked for
this work picked blind.

| Rewrite | Their picks | `judge.py` | HPS |
|---|---|---|---|
| Rich all over, 24 briefs | 13 new, 11 old | 19 new, 2 old, 3 ties | 13 new, 11 old |
| Rich in one big subject, the rest quiet, 12 briefs | 7 new, 5 old; 8 were needed | 10 new, 1 old, 1 tie | 8 new, 4 old |

That is 20 of 36, which luck alone would often give. The second also took 11 minutes a picture
against 7 at the median, and was sound less often, 33% against 58%.

**Real 3D.** A studio on three.js inside the page: true light and shadow, surfaces, shapes that melt
into each other, and people whose joints were worked out once. On 8 train briefs of people and
scenes HPS chose it once, and most of the keep judges never. People came out as clay puppets, and
the hand-made warmth of the drawings was gone. That it could be done at all made it look better than
it was, until it stood beside the shipped guide's pictures.

**More thinking.** The same guide at effort `xhigh` in place of `high`, on 24 sealed briefs. The
rule, written first, asked for 15 points more pictures that pass all five marks and 10 more that are
sound, with HPS and the keep judges not against it, in under twice the time.

| | `high` | `xhigh` |
|---|---|---|
| Pass all five marks | 33% | 38%: **not met** |
| Sound | 54% | 71% |
| HPS prefers it | 10 of 24 | 14 of 24 |
| Most keep judges would keep it | 9 of 24 | 15 of 24 |
| Median time, cost | 7.7 min, $1.11 | 12.6 min, $1.83 |

So it stays at `high`. One lead for whoever goes on, seen only afterwards: HPS chose `xhigh` for all
7 pictures of people in the exam and 3 of 4 in practice, though no more of them were sound.

- Five ideas have now failed on briefs they hadn't seen, the rewrite of the 22nd among them. What
  has moved the picture most is who makes it: an image model.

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
