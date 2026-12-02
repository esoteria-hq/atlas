# Does a chat reply advance the user's outcome?

After answering, Atlas should do what's in scope, offer the one next step worth taking (a brief
for a customer meeting, connecting the app that holds the answer), start the work on a yes, and
say nothing more when nothing worthwhile follows. Each case is a short chat in a fresh profile:
Gmail holds `evals/mailbox.py`'s mail plus two messages pointing at Linear issues, Calendar holds
a customer renewal tomorrow (and, in one case, a routine internal standup first), and Linear is
set up to connect but not connected.

`cases.json` covers both failures, each case marked `catches: missed`, `excess`, `both` or
`read` (no automatic check):

- a Connect card for Linear after the answer, when the launch blockers' status lives there;
- an offer of the brief for a customer renewal, and none for a routine standup;
- no offer after a simple question;
- a "yes" that starts the brief instead of asking again;
- a declined or unanswered offer that isn't repeated;
- "help me prepare" done directly, not offered.

The scorer checks tool calls and the usual offer wording (`scoring.OFFER`), which can't catch
every phrasing: read each report's `turns` too. A generic close ("let me know if…") and a
question card fail every case.

```sh
PYTHONPATH=. uv run python evals/chat-next-steps/run.py --model gpt-6-luna   # OPENAI_API_KEY set
```

`--label` adds to the report's name, so a run on another commit (say `--label main`) sits
beside this one. Reports go to `results/<date>-<model>[+label].json`. Each run is billed.

## Results (2026-10-22, gpt-6-luna)

`origin/main`'s prompt passed 6 of 10 (`+main`): no Connect card, no brief offer for the renewal,
nothing to say yes to, no reply offered for Sam. The next-steps prompt passed 10 of 10 (`+tuned`).
Its first wording ("When nothing worthwhile comes next, finish naturally") still offered no brief
in 4 of 4 meeting chats: the model read a meeting's time as complete. Replaying the final call
showed a narrow exit ("only when nothing would usefully follow, such as a sum or a routine internal
meeting") offers it 4 of 4 and stays quiet for the standup and the sum. Still loose: after "who
emailed me about pricing?" it may offer to open the thread, which adds little. In this eval a brief
can't be saved as a document (the fake calendar's event isn't resolved), so Atlas writes it in chat.

### Varied situations (20 cases, 3 runs each, `+general-x3`)

Ten more cases where the right step differs: the biggest task as an overdue invoice or a contract
to sign (no Connect card; a reminder drafted, a file review offered), a status that lives in
Linear (the card), deals at risk with no CRM to connect (no card; follow-ups offered), a buyer's
unanswered question (a reply offered), a reminder, an inbox catch-up, and general questions (no
offer). With the rule's own examples of next steps removed, Atlas still picked the brief for the
renewal and stayed quiet for the standup: the situation picks the step, so the rule names none.
Its exit keeps "such as a sum or a routine internal meeting": without it, the standup drew a
brief offer in 2 of 4. Read the replies, not only the pass count: "failures" there include a
reminder drafted and saved instead of offered, and a reminder refused for a missing time zone
then asked about. Still loose: in a follow-up turn it may offer to open a thread it just
summarized (2 of 9), and a Connect card sometimes comes with no answer before it (3 of 6), which
needs the engine, not the prompt.
