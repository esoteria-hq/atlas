# Atlas coordinates and delegates past two rounds of tool calls

In every run but Compose, Atlas's main instructions carry Grok Bot's "Delegating and multitasking"
rules (`atlas/harness/delegating_prompt.py`). Anything that would take more than two rounds of tool
calls goes to an executor Subagent. Atlas keeps one executor per workstream, resumed or steered for
follow-ups, with one or two running and four at most. Its to-do list is the queue. A stop request
starts with `StopSubagent` (first named `subagent_stop`) and `all: true`. It never talks to the user about executors, Subagents
or ids. A chat tells the user it started and ends its turn; a routine's, a round's or a wake-up's
run ends and is woken when its Subagents have all finished. Compose is the exception: its answer
goes into the app in front within one Press, so it does its own work. Before this, Atlas did most
work inline and delegated only "when substantial independent pieces of work justify its
coordination cost", so a long piece of research held the user's chat for its whole run.

## Considered options

- **Delegate only for independent parallel pieces (Atlas before this, Hermes).** Rejected by the
  developer: the user waits on every long job, and the chat can't take the next request.
- **Coordinate in chat only, and let background runs work inline.** Rejected by the developer: a
  routine's long research gets the same care as a chat's, as Grok Bot's routine runs do.

## Consequences

A run costs a little more: the Subagent's prompt and a parent wake for each workstream. Short
answers stay inline. A Subagent's draft is turned into its card by the main agent, so cards still
come from the main conversation. The delegation guidance is no longer in "Bigger jobs and later
checks"; a run that delegates no longer gets the plain to-do sentence, since its to-do list is the
queue.

The main agent delegates ordinary browser navigation and actions. Private sign-in fills stay
in the user's current chat: `browser_fill`, `sign_in_code`, `password_manager` and the Secure
Form let the engine fill values without showing them to either model. These tools are withheld
from Subagents and refuse unattended use. The main agent never passes a secret to computerUse;
after a private fill, computerUse can continue with ordinary website steps. This preserves the
saved-sign-in rule while changing who browses
(`2026-10-29-a-run-nobody-watches-leaves-a-login-card.md`). Compose, which does its own work,
still drives no page: like every run but a computerUse Subagent and a login card's own sign-in, it
only looks at the page and the Screen.
