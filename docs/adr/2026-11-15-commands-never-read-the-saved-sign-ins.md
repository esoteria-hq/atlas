# Commands never read the saved sign-ins

Amends `2026-10-31-one-home-folder-on-the-cloud-computer.md`: commands no longer read the saved
sign-ins or the password managers' state.

Until now, every command naming its task folder could read the saved sign-ins (every
site's cookies and local storage) and the password managers' stored data, read-only, with open
internet. Only the prompt and Auto Review stood between a command and those stores. A page or
email that talked Atlas into one `cat` put every site's session in the model's context, the
transcript and the Traces, and nothing masked it.

The user decided (November 15, 2026) that Atlas is stricter here. The browser alone uses these
stores, so no command's sandbox binds them, and they are the service's user's alone
(`cc-browser`, 0700, files 0600) rather than readable through `cc-shared`. Commands keep the CLI
logins (`gh`, `glab`, npm), which they do need.

## Considered Options

- Keep the reach and mask cookie values in command output: rejected. A command can
  transform or send a value before any masking sees it, and no task needs a site's cookies in a
  command.
- Keep the reach and make reading the stores a floor refusal: rejected. Recognising every way a
  command reads a file is a guess; not binding the folder is certain.
