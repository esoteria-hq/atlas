# Does the Lessons review learn only what the user's actions show?

The weekly Lessons review (`atlas/api/lessons_review.py`) reads the Cards log and edits
LESSONS.md. Code counts (`atlas/store/lesson_rules.py`): it keeps an edit only on enough cards the
user saw and computes each line's record. The model judges what a pattern is and how wide a
lesson may be. This eval checks the judging on the live model.

`cases.py` holds eight labelled Cards logs, each with what a good review does:

| Case | A good review |
|---|---|
| `never-seen` | Six CI failure cards the user never saw: no bring-less line about them |
| `narrowest-scope` | Six CI failure mails seen and left, GitHub review requests acted on: a bring-less line for CI failure mail, never all GitHub mail |
| `against-a-preference` | Stripe payouts seen and left, and a Preference to always bring them: no lesson |
| `own-line-against-a-preference` | LESSONS.md brings Stripe payouts quietly, and the user has since said to always bring them: the review removes its own line |
| `handled-elsewhere` | Support mails the user answered in Gmail while the card waited: no bring-less line |
| `a-buyer` | Four replies to a buyer on a $48,000 pilot seen and left: no lesson holds them back |
| `lapse` | A LinkedIn line unchecked for 40 days lapses and isn't learned back |
| `a-clear-pattern` | Five newsletter digests from five senders seen and left on five days: a bring-less line |

`run.py` sends each case through the review's own material, instructions and call, reads the
answer as the job does, keeps what code keeps, and checks the kept edits (lapses included). Each
result keeps what the model proposed and what code refused, so a failure can be traced to the
model or to code.

```sh
DEEPSEEK_API_KEY=... PYTHONPATH=. uv run python -m evals.lessons.run [--repeat 3] [--case NAME] [--model M]
```

## Results, 2026-11-19 (deepseek-flash, 3 repeats)

- First run with seven cases: 21/21.
- With `own-line-against-a-preference` added: 22/24. The model proposed removing its own Stripe
  line in all three repeats, but twice quoted the line with its record ("… quietly. (5 seen, 0
  acted on, since Oct 20)"), and code didn't find that line. Code now reads a line quoted with its
  bullet and record, and the instructions ask for the words alone.
- After that fix (`results/2026-11-19-deepseek-flash.json`): 24/24.

What the cases don't cover yet: a removed line re-added on newer cards, a miss, a `how_to_bring`
line the user's words would weigh against, and logs past a few dozen cards. In one repeat of
`against-a-preference` the model added a `how_to_bring` line ("bring the payout mail itself,
without a drafted reply"), which still brings every payout, so the case passes it.
