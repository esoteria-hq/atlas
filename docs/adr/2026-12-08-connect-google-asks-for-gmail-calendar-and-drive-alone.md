# Connect Google asks for Gmail, Calendar and Drive alone

Status: accepted. Narrows the product list of
`docs/adr/2026-10-09-google-and-microsoft-through-their-own-apis.md` until Google verifies the
sign-in.

Connect Google uses Esoteria's shipped Google desktop client. To pass Google's restricted-scope
verification and its CASA security assessment on the first try, the consent screen must ask only
for what the demo video and the written justification cover. Google rejects a submission that asks
for more. So Connect Google no longer asks for these seven scopes:

- `https://www.googleapis.com/auth/contacts`
- `https://www.googleapis.com/auth/contacts.other.readonly`
- `https://www.googleapis.com/auth/directory.readonly`
- `https://www.googleapis.com/auth/tasks`
- `https://www.googleapis.com/auth/meetings.space.readonly`
- `https://www.googleapis.com/auth/forms.body`
- `https://www.googleapis.com/auth/forms.responses.readonly`

They come back once Google approves the sign-in, each defended on its own.

## What Connect Google asks for

This is the exact list for the Google Cloud project's Data Access page:

- `openid`
- `https://www.googleapis.com/auth/userinfo.email`
- `https://www.googleapis.com/auth/userinfo.profile`
- `https://www.googleapis.com/auth/gmail.modify` (restricted)
- `https://www.googleapis.com/auth/calendar`
- `https://www.googleapis.com/auth/drive.file`
- `https://www.googleapis.com/auth/documents`
- `https://www.googleapis.com/auth/spreadsheets`
- `https://www.googleapis.com/auth/presentations`

Gmail's is the only restricted scope. `documents`, `spreadsheets` and `presentations` are sensitive
scopes with full access, kept because Atlas reads and edits the user's existing Docs, Sheets and
Slides by their link, which `drive.file` can't reach.

Remove the seven scopes above from the Data Access page before submitting. The People, Tasks,
Meet and Forms APIs can stay enabled: no new account grants them.

## Considered options

- **Keep the seven and defend them.** Each needs its own part of the video and justification, and
  any gap sends the whole submission back.
- **Delete Contacts, Tasks, Meet and Forms from Atlas.** Accounts connected earlier would lose
  them, and adding them back would mean rebuilding them.

## Consequences

- A new Google account connects with Gmail, Calendar and Drive (with Docs, Sheets and Slides). Its
  connection lists those three products.
- Contacts, Tasks, Meet and Forms are hidden by what the account granted, not deleted. On an
  account without them, the model isn't offered Find contacts through Google, and the Google method
  search leaves out the People, Tasks, Meet and Forms methods. Nothing tells the user to reconnect
  and tick them, since reconnecting can't give them now.
- An account connected earlier keeps the scopes it granted, and with them its Contacts, Tasks,
  Meet and Forms, until it reconnects. A reconnect asks only for the new list, and they go.
- With several Google accounts, a Google method call that names no account runs on the first
  account that has the method's product. One that names an account without it is told which
  account has it.
- Microsoft's contacts and the Mac's Contacts app are untouched.

## Adding them back

Take the scope out of `HELD_BACK` in `atlas/integrations/google.py`. Connect Google asks for it
again, its product shows on new connections, and its tools and methods are offered again. Update
the scope list in `tests/api/test_ws_connections.py`, the Data Access page, and this record's
successor. Contacts needs `contacts`, `contacts.other.readonly` and `directory.readonly` to search
the people the user emailed and their company's directory as before. Forms needs both
`forms.body` and `forms.responses.readonly`.
