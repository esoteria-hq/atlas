# Mail.app and Contacts are reached on the Mac

Atlas reached email only through Gmail and Outlook, and contacts only through Google and Microsoft,
so a user whose mail lives in iCloud, an IMAP host or a company's own Exchange, set up in Mail.app,
had no email in Atlas, and texts showed numbers, never names. Grok Bot reads both on the Mac. Now
Atlas has two more Mac-only connectors, switched on by the user like Notes and iMessage:

- **Mail** (`apple_mail`): fixed JXA scripts in Mail.app (`desktop/src/main/apple-mail/`), the
  user's words only as arguments, as Notes is reached: accounts, search (subject or sender, the
  last days, unread only), read (20,000 characters) and drafts saved in Drafts, then looked for
  there. Reading never marks a message read, and nothing is sent from Mail.app.
- **Contacts** (`mac_contacts`): the Helper's `contacts-*` commands over `CNContactStore`, numbers
  given again in international form so they can be texted, and names for the handles in texts.

Both keep Atlas's connection: the engine asks the desktop over the device line, and Atlas.app holds
the permissions (Automation for Mail, Contacts for Contacts), each asked when the user switches the
connector on, never in the middle of a task.

## Considered options

- **A separate helper app holding the permissions, as Grok Bot ships:** a second signed app to
  build, notarize and keep running, for no permission Atlas.app can't hold itself.
- **Mail's Envelope Index database and `.emlx` files:** faster, but its folder and schema change
  between macOS releases, and it needs Full Disk Access for reading mail.
- **The AddressBook database for Contacts:** undocumented, where `CNContactStore` is Apple's API.

## Consequences

- An engine must understand `mac_contacts` and `apple_mail` before a desktop that has them on says
  so in its hello: deploy the engine first.
- A draft Mail took but that didn't show in Drafts is reported as maybe not kept; a draft cut off
  by the script's time limit is uncertain, as any change on the Mac is.
- Windows has neither.
