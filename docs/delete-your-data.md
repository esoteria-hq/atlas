# Delete your data

Atlas keeps what it reads on the computer it runs on, in your Atlas profile (`~/.atlas`). There
are three ways to delete it, from one app's data to all of Atlas.

## Disconnect Google and delete what Atlas read

1. Open **Connectors**, find Google under **Connected** and press **Manage**.
2. Press **Disconnect**. Atlas asks what to do with what it already read from that account.
3. Choose **Delete it**, then press **Disconnect**.

You have 30 seconds to undo. After that Atlas signs out of your Google account, so Google stops
giving it access, and deletes what it kept from that account:

- the changes it noticed in your mail, calendar and files;
- the threads and quotes it read when it first looked through your mail;
- the passages it read to learn from;
- the meetings from that calendar it didn't record, with their briefs.

It keeps what you and Atlas made: your chats, your Rolodex, what Atlas knows about you, its cards
and What Atlas did, meetings it recorded with their write-ups, and the files it put in your Drive,
which stay in your Drive. To delete those too, use Forget everything below.

If Google can't be reached when you disconnect, Atlas deletes the data anyway. To be sure Atlas
no longer has access, check [your Google Account's third-party connections](https://myaccount.google.com/connections)
and remove Atlas there.

Choosing **Keep it** instead disconnects Google and leaves what Atlas read, so it still knows it if
you connect again.

**Switch account** asks the same question about the account you leave: choose **Delete it** there,
and once you've signed in to the new account Atlas deletes what it read from the old one, as above.

Atlas can delete only what it keeps. What it already sent to its AI, and to the other companies
Connect Google names before you sign in, stays with each of them under its own terms; their privacy
policies say how to ask them to delete it.

## Forget everything

Open **Settings › Privacy** and press **Forget everything** under **Export or forget everything**.
Press **Export everything** first if you want a copy.

Atlas deletes every chat you've had with it, what it knows about you and your Rolodex, at once.
This can't be undone. It keeps:

- people who asked not to be written to, or whom you left out, by their address alone, so Atlas
  never writes to them;
- your meetings and their write-ups, and your routines;
- your connected apps, which stay connected. Disconnect Google as above to stop Atlas reading it.

## Remove Atlas and all its data

Disconnect Google first, so Atlas signs out of your Google account. Then, on a Mac or Linux:

```sh
curl -fsSL https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.sh | bash -s -- --uninstall --remove-data
```

On Windows, in PowerShell:

```powershell
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.ps1))) -Uninstall -RemoveData
```

This stops Atlas's engine, removes its code and deletes your Atlas profile with everything in it:
chats, Rolodex, memory, sign-ins and keys. On a Mac it also deletes the Vault key Atlas kept in
your login Keychain. On a Mac or Linux with Docker, it also removes Atlas's cloud computer and its
data.

It doesn't remove the Atlas app itself: drag Atlas from Applications to the Bin on a Mac, or delete
`~/Applications/Atlas.AppImage` on Linux.

## Questions

The esoteria [privacy policy](https://esoteria.ai/privacy) says how esoteria handles your data.
