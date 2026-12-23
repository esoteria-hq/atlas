# A chat waits out a plan's limit

Work Atlas started itself waited for a plan to reset and carried on. The user's own chat ended in an
error telling them to send it again, and an Atlas Code turn did the same with the work half done.

## Decision

At a plan's limit a chat's turn waits, as other work does (`plan-limit`, `harness.plan_limit`),
and later goes on in the same turn. Nothing it had done is lost or done twice, and nothing is
asked again in the user's name.

- **The user chooses what happens** (`at_plan_limit` in config.yaml, Settings › Models):
  - `switch`, the default: the other connected plan answers. With none left, the chat waits for the
    first to reset and carries on by itself.
  - `wait`: it waits for the plan it was on. Nothing goes to another.
  - `ask`: it stops, and nothing is scheduled until the user says.
- **One card says it**, in place of the error: whose limit, when it resets, and each way to go on
  sooner. The user's other plan or program is there only if it has room. Their paid key is
  there too, never used without that press. Stop ends the turn.
- **In Atlas Code, `switch` waits**: another program is always the user's press
  (`2026-12-22-work-carries-on-with-another-ai.md`).
- Giving the chat another model, or another program, sends a waiting turn on at once. Try now asks
  the plan again whatever it said last, for a user who raised their limit.
- A limit that never said when it resets schedules nothing in a chat: it waits for the user.
- `plan_limit_waits` keeps whose limit it is and when it resets. When the task goes on is
  `task_retries`', as for every other wait.
- Compose and a question asked outside a chat still end saying so: someone waits on the answer there
  and then.

**The chat keeps where another AI took over** (`store.ai_changes`), and why: "Claude is at its limit
until 2:29 am. ChatGPT takes it from here". It sits where the new one's first words are, in the
middle of a reply too. It is a table of its own: a new field on a message can't be read by the
release before.

**The next program can look up the whole chat.** The record it is told is cut to 20,000 characters.
When that leaves something out, all of it, with what commands printed, is in a file for that turn,
in a folder only the user can open, deleted when the turn ends.

## Considered options

- **Switch coding programs by itself.** Rejected again: another company would get the code, on
  another account, with no one asked.
- **Several accounts of one provider, used in turn,** as Orca offers. Rejected: the providers' terms
  bar working around a plan's limits.
- **Ask by default.** Rejected: a user who connected a second plan did so for this.

Learned from Orca (MIT, github.com/stablyai/orca: carrying on at a reset, telling the next agent to
begin with where the work stood) and Capy (its line when a plan is used up). No code of theirs is
used.
