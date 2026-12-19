# The Rolodex's score

Scores the Rolodex, so a change to it can be checked against the Rolodex before the change: a
new kind of page, chat summaries, a different nightly pass, a bigger index. It works the way
Perplexity measured Brain, its knowledge wiki ("Brain: Agentic memory as a knowledge wiki",
August 2026): made-up users whose memory is filled by the real pipeline, and questions whose
answers sit in specific evidence.

It runs on DeepSeek (`deepseek-flash`), the model Atlas uses for everything. It measures the
Rolodex, not the model.

## What it does

Each file in `users/` is one made-up user: their mail threads and meetings (dated in days before
the run, so every run is "now"), the people in them, and twenty questions about the mail. Four of
them also hold fifteen past chats (`chats`): earlier conversations with Atlas, each with the title
Atlas gave it, and three more questions whose answers sit only there. For each user, `run.py`:

1. **Fills.** A fresh profile whose Gmail and calendar (the tests' fake Google) hold the user's
   mail connects Google. The Rolodex's own readings run until the first fill is done and no
   reading is at work. Only the Rolodex's work runs; briefs, routines and the memory upkeep
   don't. Then the user's past chats are written into the profile as the app keeps them, each
   begun its `days_ago` before the run.
2. **Asks.** Each question is typed into a fresh chat, with no background work running, twice
   by default (`--tries`): the model answers a little differently each time, and a difference
   that holds over both tries is one to trust. Every chat runs in its own copy of the filled
   profile. A chat may bring a page up to date with what it found (the chat's prompt asks it
   to), and without the copies a later question would start from that page, so the score would
   hang on the order the questions ran in. Whether a chat changed the Rolodex is kept
   (`changed_rolodex`).

## What it scores

For each chat (`scoring.py`):

- **right answer** (`passed`): the answer names every fact in `must`, in any of the ways listed,
  and none of `must_not`. Matching is on lowercase text with thousands commas taken out, so
  `48000` matches "$48,000".
- **evidence opened**: of the question's `evidence` threads and past chats, the share Atlas
  opened: a thread by reading it or a Rolodex source note that names it, a past chat by reading
  it (`ReadTranscript`) or as a search's top result, which comes with the messages around its
  match. A search's other results carry one matching message each, and browsing the recent chats
  lists them with none, so neither opens a chat.
- **subject's page read**: whether it read the Rolodex page of the person the question is about,
  or their company's.
- the **lookups** (tool calls but telling the user and the Status line), the **seconds**, and
  the chat's **tokens and cost**.

And for each user's filled Rolodex (`page_check.py`, unless `--no-page-check`): thirty of the
lines its pages state, drawn the same way each run, judged by the same model against the user's
mail and meetings as supported, unsupported (nothing says it) or contradicted (the mail says
otherwise). The share not backed is the pages' error rate, the number a change to how the
reading writes or checks pages should lower.

The report sums them over every question and by kind of question: `who`, `changed` (a value a
later email replaced), `owed` (a promise either way), `preference` (how someone likes to work,
said once), `old detail` (months back), `across threads` (more than one thread needed),
`introduction` (who knows whom), `detail` (a fact stated once inside a longer email: a spec,
a list, a figure), `described` (someone described, never named), `deal` (a deal's story beyond
its stage and amount: what was offered and on what terms, why it moved or slipped, who signs off,
what changed between two emails, each answer resting on two or more of that deal's messages),
`topic` (work that spans several of the user's people across threads, such as a fundraise, a
hiring round or a launch, each answer needing facts from two or more people's threads), and three
kinds answered only in a past chat: `chat title` (a message that only makes sense with its chat's
title, such as "yes, send it at 40% off" in a chat titled for one deal's pricing; no content word
of the question but the title's subject is in the chat's messages, not even as the start of a
longer word), `chat drift` (said after the chat
moved off the subject its title names) and `past chat` (said in a message that names its subject,
the same subject a drifted chat's title names, so a search for it also meets that chat). It also
keeps each user's reading: done or not, seconds, cost, the pages written (people, companies,
groups, deals and topics) and log.md.

## Checking a change

1. On `main`, score the Rolodex as it is: `run.py --label before`. Commit the report, or use the
   newest one in `results/` if nothing in the Rolodex changed since.
2. On the change's branch, score it the same way: `run.py --label after`.
3. Set them side by side:

   ```sh
   PYTHONPATH=. uv run python evals/rolodex-score/compare.py \
     evals/rolodex-score/results/<before>.json evals/rolodex-score/results/<after>.json
   ```

`compare.py` lists first the questions that got worse (right on every try before, wrong on every
try now), then those that got better, then those whose tries disagree, which count neither way.
Then the sums and each kind of question side by side, then what each user's reading wrote (pages
by kind), how long it took and what it cost. It compares only the questions both reports asked
and lists the rest, so a change that adds questions for a new kind of page is scored on the old
ones like for like.

A change that adds questions (deal pages, say) runs the new users' or questions on `main` too,
so they have a before.

A change to how a chat uses the Rolodex (its search, its index), not to how the reading fills
it, is scored on the same filled Rolodex both times, so a difference between two fills can't
pass for the change: run the before with `--keep <folder>`, then the after with
`--filled <folder>`, which asks on those profiles with no fill. The after's engine opens each
profile as an upgrade would, so a change with a migration (a rebuilt search index, say) is
scored on the before's profiles as that migration leaves them. Past-chat search is scored this
way: the before on `main` with `--keep`, the after on the change's branch with `--filled`, its
`evals/rolodex-score` replaced by the one the before ran.

## Running it

Every call is billed. From the repo root, with `DEEPSEEK_API_KEY` in the environment:

```sh
PYTHONPATH=. uv run python evals/rolodex-score/run.py                          # every user
PYTHONPATH=. uv run python evals/rolodex-score/run.py --user maya-brightline    # one (repeatable)
PYTHONPATH=. uv run python evals/rolodex-score/run.py --question acme-amount    # some questions
PYTHONPATH=. uv run python evals/rolodex-score/run.py --user maya-brightline --limit 1
PYTHONPATH=. uv run python evals/rolodex-score/run.py --label before            # name the report
PYTHONPATH=. uv run python evals/rolodex-score/run.py --keep /tmp/rolodex-homes # keep the profiles
```

The report goes to `results/<date>-deepseek-flash[+label].json` with every chat, the `summary`,
each user's `fills` and the `commit` it ran on (`+changes` when the engine's code differed from
it). `--keep` keeps each user's profile, to read the pages or open them in the app.
`--token-trial <name>` works as in every eval (`evals/README.md`).

The tests' fake Gmail ignores a search's words (it keeps only `after:`, `before:` and
`rfc822msgid:`), so a chat's mail search lists threads without finding the one that names a
word. A fact the reading left out of the Rolodex is reached only by opening the right thread
from its page's touches, much harder than with real Gmail. That suits a score of the Rolodex,
but an answer missed here may still be found by the real app.

Time and cost: each user's first fill takes about five minutes and a few cents; each chat about
ten to thirty seconds and under a cent. Limits: each first fill may spend $5, each chat $2 and
each day $20 (`LIMITS` in `run.py`). A fill not done in an hour (`--within`) is reported as not
done, and its questions are still asked.

## Adding a user

Copy a file in `users/` and keep to its shape:

- 18 to 28 threads over most of a year, three meetings, twenty questions about the mail (two of
  them `deal` and two `topic`), and noise
  (newsletters and receipts labelled `CATEGORY_PROMOTIONS` or `CATEGORY_UPDATES`, an unanswered
  pitch).
- Every real person's thread has a message from the user (`me`): the reading keeps no one the
  user never wrote to.
- An answer the eval checks never depends on the day it runs: no dates or weekdays in `must`.
- Each fact in `must` is listed in every normal way to say it, lowercase, numbers without
  commas, and never as a short word that matches by accident.
- `must_not` only for a value no right answer mentions; a right answer often gives the old value
  as history.
- Past chats are optional. Each has a title and its messages (`user` or `assistant`); a
  question answered in one names its id in `evidence`, and holds a fact no email does. Every
  chat that holds an answer has more than ten newer chats, some naming the same people without
  the answer: a chat can browse its ten most recent chats by title, and the score is of
  search, not of browsing.

One user breaks the 18 to 24 threads on purpose. `noor-largebook` is the large user: about 215
people at 45 companies and some 250 threads, most of them months old. Its questions are each about
someone last in touch 150 or more days ago, so far below the most recent people a chat sees in the
index first. It scores a change to how a chat finds pages in a big Rolodex. `make_large_user.py`
writes it (`uv run python evals/rolodex-score/make_large_user.py`), the same file every time;
change the script, or the hand-written mail it reads (`large_user_mail.py`, and
`large_user_deals.py` for the deal and topic questions), and run it again rather than editing the
file by hand. Its first fill reads
far more mail than the others, so it takes longer and costs more.

`tests/evals/test_rolodex_score.py` checks every user's file (`problems` in `run.py`), the
scorer and the comparison, and runs a question through the engine and its scorer on the fake
model. It never calls a real model.
