# Mail nothing tells Atlas about is read every few minutes

Status: accepted (2026-11-30). Amends "Nothing else is read on a timer" in
[A quiet Google account is read anyway](2026-11-25-a-quiet-google-account-is-read-anyway.md) for
mail.

## Context

Gmail tells Atlas of new mail through Pub/Sub push, and Outlook through a Graph subscription. Only
the server's route broker sets either up (`connections.instant_sources`), so a Self-hosted Atlas
has neither. Its mail reader read once as the account connected, then rested until a wake that
never came: proactive work never saw a new email (ESO-625).

## Decision

- **A mailbox nothing tells Atlas about rests three minutes.** When a mail read reaches its end,
  its next read is when a notice wakes it if Gmail's push or Outlook's mail subscription is set up
  for the account, else `quiet_sources.READ_UNTOLD_MAIL_EVERY` (180 s) later
  (`quiet_sources.mail_rests_until`). The first read as the account connects rests the same way.
  The read is the reader's own incremental one (`source_observers._mail`), so a new email reaches
  the Decision model as one from a notice would.
- **Whether a notice will come is the account's own fact**: the push binding the route broker's
  setup saved for it (`quiet_sources.told_of_mail`), not whether the engine has a route broker.
  Every reader with push keeps resting until woken, as before.
- **Three minutes.** A reply is seen about as soon as a person glancing at their inbox would see
  it. A read with nothing new is one incremental call (Gmail's `history.list`, Graph's mail
  delta) and no model call: 480 a day per mailbox, well inside either provider's per-user
  limits.
- **Only mail.** Calendar, Drive, Slack, Linear and GitHub keep the old rule. The Round still
  leaves out the apps that can tell Atlas of their changes (`capabilities.TELLS_OF_CHANGES`) even
  where none is set up to.

## Consequences

- On the server, a mailbox whose push couldn't be set up (another profile holds the account, a
  setup that failed) is read every three minutes too, until a setup succeeds; before, it went
  unread after its first read.
- On the server, mail read in the moment between connecting and its push being set up is read
  once more three minutes later, then rests until woken.
- A mailbox nothing tells Atlas about is not one of `quiet_sources.readers`, so an hour of failed
  reads raises no unread episode or Stuck card for it.

## Considered options

- **Decide by the route broker's presence (`RouteBroker.present`).** One fact for the whole
  engine, but a reader is woken by its binding, not by the broker: with a broker and no binding
  nothing wakes the reader either.
- **Wake untold mail from `quiet_sources.wake_quiet`, as a quiet Gmail is.** It would bring the
  unread episode for free, but also count a mailbox the user's grants no longer let Atlas read.
- **Have the Round go over mail.** The Round runs hourly through the user's day and starts model
  work; an incremental read every three minutes is sooner and costs no model call.
