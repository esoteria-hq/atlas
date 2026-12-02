# Suggestions are written from a ground code gathers, by one side call

Status: accepted (2026-11-19). Spec: `.scratch/personal-suggestions/spec.md` (ESO-217).

Every suggestion Atlas shows outside a card or a chat reply (a page's "Say …" chips, the new
chat's starters, Home's door line, an empty Needs you, a list page's example) is written the same
way: **code looks up, one call writes.** Code reads the **ground** from Atlas's own store and
files, with no model and no network: who the user is (their name, addresses, memory as the chat's
prompt shows it, connected apps, skills, latest chats), their day, the page's subject looked up
by the id the desktop names (a meeting, a person, a company, a document), and what was asked,
picked and ignored there. Each part is bounded and fenced as material. One strict-JSON side call
(`atlas.side_model`, recorded as task `rolodex`) then writes the suggestions from the page and
its ground. The agent that researches runs only when the user picks one.

Why: the user wanted each suggestion fitted to the page first, its content second and their own
work third, and the earlier chips read as topics anyone could get ("Ramp and the funds"). Only
the store knows the page's person, what is already prepared for them and which promise is done,
so code gathers that; one call per page keeps a page opening fast and cheap.

## Decisions inside it

- **Memory and Rolodex facts now go to two side calls,** `page.suggest` and the day's starters,
  besides the chat's own prompt, and so do the words of the user's drafts waiting on Needs you
  or in one of their chats (their subject and the start of their body, at most 240 characters each, read from the card in
  Atlas's store, never from the mailbox). It is the user's own data sent to the same model the
  chat sends it to, read from the current memory snapshot without forgotten lines, never a Vault value, and
  fenced so a line can't act as an instruction. A single Forget takes the suggestions shown and
  picked that name what it forgot (a forgotten person also by their first name alone) and clears
  the kept starters and page answers (`suggestion_events.forget_holding`), and a connector's why
  is counted again once any Glance it counted is gone, as
  `docs/adr/2026-10-31-forget-purges-everywhere-and-keeps-a-marker.md` requires.
- **The day's starters are prepared ahead, by an own-work step after a Round** (`RoundEnds`, a
  step of each pass) **and by a read**: `starters.today` returns at once what still stands and,
  when nothing kept fits the day, starts the call in a one-off task. Like `page.suggest`, it is a
  read that may start a model call; no user intent changes anything, so it carries no request
  key. A read tells the page when an owed call may begin (`again_in`), and the page reads again
  then, within a bound.
- **A kept answer does not outlive its fact.** A page's answer is kept under its page, today's
  date and the parts of the ground a suggestion can rest on (the subject, a waiting draft's words
  among it, memory, what was asked and ignored there); colour (apps, skills, chats, the day's meetings and items, what was picked
  lately, a Rolodex page's overview, which stands in the key by its page's words) never makes a
  page ask again.

## Considered options

- **An agent per suggestion.** Too slow for a page opening and many times the cost; it repeats
  the research the chat agent does when a chip is picked.
- **One block of user context alone.** The same for every page, so it cannot know the thread
  with this page's person or that a promise is done.
- **The Round's run writing the starters.** A prompt change to proactive work for a hint.
- **Parsing the page's lines to find its subject.** The desktop knows the id.

## Consequences

- Cost: more pages ask the model. Held by the kept answer, the desktop's 0.8 s stay before a
  page asks, a list page asking at most every 30 minutes, and the bounded ground.
- A wrong personal suggestion is worse than a generic one. Held by "rests on a fact" in the
  prompt, none when nothing earns one, and the Ignored suggestion rule.
