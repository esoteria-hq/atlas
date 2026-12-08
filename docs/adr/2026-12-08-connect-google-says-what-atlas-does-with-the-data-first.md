# Connect Google says what Atlas does with the data first

Status: accepted (2026-12-08).

Google's Workspace API user data policy, as updated in 2026-09, asks an app that sends Google data
to an AI for an in-app notice right before Google's consent page (not only in a privacy policy), an
affirmative opt-in, a prominent link to the privacy policy, and help on how users delete their data.
Reviewers of a restricted-scope app also look for a clear way to delete what it stored. Before
this, the Connect Google drawer listed what Atlas reads and asks first, had no privacy link, named
no AI provider, and said disconnecting deletes nothing Atlas read.

## Decision

- **A notice comes before Google's page, wherever a Google sign-in starts.** The Connect drawer,
  Add another account, Switch account, a chat's Connect card, Home's mail offer and onboarding's
  Connect all say it first (`app/connectors/data-notice.tsx`; `useSignInHere` opens it as a drawer).
  It says what Atlas reads (Gmail, Calendar, the Drive files it makes, Docs, Sheets and Slides),
  what it drafts and when it sends, that what it reads stays on the computer Atlas runs on, which
  AI gets it, and links Esoteria's privacy policy and website. Only its "Agree and continue to
  Google" starts `connection.start`; "Not now" starts nothing.
- **The AI is the one set now, in one slot.** `model_key.get` answers `recipient`: the company
  behind the user's own key or subscription, else behind the model this Atlas runs on, or none
  while Atlas has no AI. The notice says it in one line, and Agree waits until it is read. It
  never says whether the provider trains on the data: how Atlas treats a provider that may is
  decided later, and would change that one line (block or warn per provider).
- **Disconnect Google asks: keep what Atlas read, or delete it.** Keep is the default and works as
  before. Delete sends `connection.remove` with `forget`, which deletes what Atlas kept from that
  account (`store.connection_forget`), even when Google won't sign Atlas out, before the
  connection goes so pressing again finishes a removal that stopped partway. The chats, Rolodex,
  memory, cards, meetings Atlas recorded and the files it put in Drive stay: they are what the user
  and Atlas made, and Forget everything deletes them. Only Google offers the choice for now.
- **Settings › Privacy links the privacy policy and esoteria.ai**, and
  [`docs/delete-your-data.md`](../delete-your-data.md) is the help page on deleting data.
