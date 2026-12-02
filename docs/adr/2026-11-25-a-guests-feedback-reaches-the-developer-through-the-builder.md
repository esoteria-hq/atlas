# A guest's feedback reaches the developer through the builder

Status: accepted (2026-11-25). Builds on
[An invite link gives a free week that starts in the app](2026-11-25-an-invite-link-gives-a-free-week-that-starts-in-the-app.md).
Linear ESO-410.

Invited guests get a free week. Whether they are impressed and would pay is the developer's test
of whether Atlas has product-market fit, so what they say has to reach him without his asking.
Four ways in, one place it lands:

- **Atlas asks in chat.** On day 2 ("what did you try, what was confusing?") and day 6 ("would
  you pay to keep this, and why not?") Atlas starts a turn of its own in a chat it starts for the
  week, "Your free week": Grok Bot's hidden wake (`chat_wakes.own_turn`), the way a Comeback or a
  decided card wakes a chat. The model speaks through SendToUser as in any turn. The guest's first
  message in that chat after each ask is their answer.
- **Tell us.** A button in the rail, so in the app and on the website alike, keeps a few words
  (`feedback.send`).
- **The Plan-ended page.** A guest whose week ended unpaid is asked one question there, "What
  would have made Atlas worth paying for?", until they answer it; only their first answer is kept.
- **The report.** `profilectl guests` prints each guest: installed (first desktop sign-in),
  connected Gmail, came back on day 3 or later, invited anyone, how their week stands and what
  they said. The builder posts the same report to the Accounts Slack channel once a day, quoting
  only what was said since the last one.

## Where it lives

What a user says in the app is kept in their profile (`feedback`, and the asks in `guest_asks`).
The builder, already reading each profile's database read-only as root for its model problem,
reads it at every sweep and copies each item once into the Accounts store's `feedback` table. The
Plan-ended page's answers go straight there, since a Locked profile isn't running. Every new row
there goes to the Accounts Slack channel (`ACCOUNTS_SLACK_WEBHOOK`) once, marked told only after
Slack took it: a Slack out of reach hears it at a later sweep, and a crash between the post and the
mark posts it twice rather than never. A row outlives its
Account and its profile, keeping the email it came from.

The profile can't read the Accounts store, so the builder tells a guest's profile of their week
through `atlas guest-week`, run as the profile's user, once the profile is built and again when
they pay. A guest who paid is asked nothing more; a user the builder never marked is never asked.

## Considered options

- **The gateway passes the guest's week on each request.** Rejected: the engine's asks run on its
  own clock with no request in sight, and a header would be a new trusted input on every call.
- **Fixed words posted in the chat, no model run.** Cheaper and certain, but Atlas speaks through
  SendToUser in its own voice everywhere else
  (`docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md`), and a posted message with no
  turn behind it reads as a notice, not a question the guest answers.
- **Ask in the guest's latest chat.** Rejected: the ask lands in the middle of their work, and
  telling their next message apart from an answer gets guesswork. A chat of its own makes the
  first reply the answer.
- **The model records the answer with a tool.** Rejected: a judgment call where a rule does; the
  first reply after an ask is the answer, and every later word stays the guest's own chat.
- **A web page for the developer.** There is no admin sign-in on the website, and building one
  for a report is more than the week needs; `profilectl guests` and the daily Slack post cover it.
- **Linear through the feedback factory.** The factory runs on the developer's Mac and reads only
  WhatsApp; taking server feedback would mean a standing SSH login to the server from an
  unattended launchd job, and its agents would start "fixing" product opinions. Slack it is; a
  pull from `profilectl guests` into the factory stays possible later with no Linear key on the
  server.
