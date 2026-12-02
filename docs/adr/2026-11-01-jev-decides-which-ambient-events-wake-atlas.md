# Jev decides which ambient app changes wake Atlas

Amended by [Jev's wake starts a Wake-up directly](2026-11-05-jevs-wake-starts-a-wake-up-directly.md)
(2026-11-05): its wake starts the Wake-up with nothing between, it decides every app and Mac
change, and Promotions move from code's stops to it. Amended by
[Automated mail wakes Atlas only when the user asked it to watch that thing](2026-11-11-automated-mail-wakes-atlas-only-when-asked.md)
(2026-11-11): a stop question, asked of email and chat only, for messages no person wrote, lifted
by "asked to watch" and "ends item", and by a sure "buyer" or "money"; for such mail, being
about an open item no longer lifts "nothing to act on", while a sure "buyer" lifts it for any
change; and the state shows the mail's list and machine headers and the user's standing checks.
Amended by
[What the user asked Atlas to watch always wakes it](2026-11-18-what-the-user-asked-atlas-to-watch-always-wakes-it.md)
(2026-11-18): news about an Open item the user asked for and Atlas still tracks wakes Atlas
without asking Jev when the item cites its source, and whatever the stops say when Jev matches it
to the item.
Amended on 2026-11-19 (ESO-242): a Google Drive document Atlas has read before reaches Jev as
what changed since that read (the words taken out and put in, a few words around each, at most
eight edits) and who changed it last, not as the whole document again. Read whole, a typo fixed in
Dana's proposal woke Atlas in three runs of three (`2026-11-19-09-38-10-24629` and the two after
it): Jev scored the ask and the price the document already held (`ask_or_promise` 0.66-0.73,
`money` 0.68-0.73) and `nothing_new` only 0.35-0.51. The earlier text is the newest observation
of the file whose context Atlas still keeps, a day past its handling, so nothing new is stored
and nothing is kept longer; a document with no complete text kept reads whole, as the first time.
Amended by [Atlas reads a document's comments with its changes](2026-11-19-atlas-reads-a-documents-comments-with-its-changes.md)
(2026-11-19, ESO-243): a Drive document's change also brings its comments and replies new since
Atlas last read them, or its open ones the first time, each read as who commented on which words,
saying what, mentioning or assigning whom.
Amended on 2026-11-25 (ESO-283): "nothing new" also names a message that only thanks or
acknowledges what came before, with no ask or news of its own. "Thanks!" on the user's slides
scored it 0.66-0.75 against the 0.7 stop, its ask 0.24-0.35 against the 0.3 yes, and woke Atlas 5
times in 32; named, it scores 0.94-0.96 and stays asleep 20 in 20, while a reply that accepts a
quote or commits to buy scores it lower than before (evals/noise, 2026-11-25).

Amended on 2026-11-25 (ESO-284): a stop question, **scam**, asked of email and chat only: the
change looks like phishing or a scam, a sender the user shows no dealings with pressing them to
pay, sign in, click or share details. Only "asked to watch" lifts it. An "overdue invoice" from an
unknown domain scored money 0.87, problem 0.76 and buyer up to 0.73 and woke Atlas 12 times in 12
on the real Decision model, though no fact in code can tell it from a new vendor's first bill (a
fraudster's own domain passes sender checks, and a new lead is an unknown sender too). Asked, it
scored scam 0.97-0.98 and the gate's new lead, failed customer payment and own renewal 0.04-0.06
(evals/noise, 2026-11-25). The Wake-up such mail started brought at most a fraud warning; the
user loses that warning, which the mailbox's own spam filter usually gives.

Before a change from an app that tells Atlas of changes becomes an ambient Wake-up, Jev (TypeSafe's System One decision model) answers one fixed rubric about it in a single call: six yes questions (about an open item, an ask or promise, a date, money, a buyer, a problem) and three stop questions (the user's own rule, nothing to act on, nothing new), each a probability of yes, plus which open item it is about. Code wakes Atlas when a yes question reaches 0.3 and no stop question reaches 0.7, and "nothing to act on" never stops a change about an open item (`atlas/api/ambient_decision.py`). `2026-10-14-proactive-events-go-directly-to-atlas-first.md` deferred Jev until the event-to-card path was proven; in the user's profile every one of 195 mail notices started a full model run while almost all of them deserved none, so the user chose Jev over coded filters (newsletter, known sender, thread moved on), which can't judge what matters to a sales rep: a new lead is an unknown sender. A rubric rather than one "is this important?" question, because Jev judges narrow questions well and each kept score says which question let something through; low yes and high stop thresholds bias it to wake, because one extra run costs little and a missed client email costs a lot. Jev reads the change and its thread, one line per open item and the user's rules, never tools, so it stays fast and cheap. Code keeps the stops that are facts (switched-off apps, spam, Promotions, Atlas's own sends, duplicates); a routine's events, Atlas's own timed looks, first discovery, connection assessments and briefs never reach Jev. No key, a failed call or a slow one wakes Atlas. The change's content goes to TypeSafe: confirm their data retention before setting the key on a real user's profile.
