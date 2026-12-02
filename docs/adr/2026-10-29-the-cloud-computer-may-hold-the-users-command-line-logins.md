# The cloud computer may hold the user's command-line logins

Narrows `docs/adr/2026-10-10-each-rep-has-a-cloud-computer-that-holds-no-tokens.md`.

Amended on 2 Nov 2026: **any** CLI keeps its sign-in, not only gh, glab and npm. Grok Bot's
computer keeps a `cli-config` folder of the home folder's sign-in places (`~/.config`, `~/.aws`,
`~/.ssh`, `~/.docker` and the rest, in its `persist-cli-auth`); Atlas keeps the same folders in
the logins folder (`cli-logins/home/`) and binds each by its descriptor over the home folder in
every command's sandbox, with XDG's folders and git's global settings pointed there. The rule that
a CLI was supported only when its programs could be fixed by variables goes: the developer chose
Auto Review, which checks every command, as the guard, as on Grok Bot's computer. gh, glab and npm
keep their variables, so their saved sign-ins still open. Grok Bot also keeps `~/.netrc`, a
file: bound alone it would break a CLI that saves by renaming over it, so the home folder's
`.netrc` is a link to `cli-logins/home/.netrc`, and a file renamed over that link is taken back
into the logins before the next command, only when it is private and has no other name (one
the browser's user, which may write in the home folder, put there never replaces it). Before this,
the home folder held these folders for real; the first sandboxed command moves each the home
folder still holds, and its `.gitconfig` as git's global settings, into the logins once, so the
bind doesn't hide a key or sign-in made earlier; one the logins hold already is never replaced.
Only a sandbox that binds the kept folders gets their descriptors: one inherited unbound would
lead out of the sandbox.

Amended by [One home folder on the cloud computer](2026-10-31-one-home-folder-on-the-cloud-computer.md):
CLI logins now reach every command of every task (chat, routine, Subagent, any trigger), not only
the user's own chat. Following Grok Bot, the system prompt forbids copying or sending cookies, CLI
logins or password-manager data, and Auto Review treats sending them out as an action nobody
asked for.

That decision kept every token off the cloud computer, so its terminal needed no cards: a command
couldn't post as the user. Grok Bot lets `gh`, `glab` and similar tools sign in once on its
computer and keeps the login for every later run. The user wants the same.

The cloud computer may now hold the CLI logins the user sets up. They live in a per-user folder on
the data disk, mounted into each command's sandbox and unreadable by the browser's user. Website
sessions stay unreadable by commands.

Because a signed-in command can now act as the user, **every cloud computer terminal command goes
through Auto Review**, decided in per_4's "Auto Review checks actions under a code floor" (branch
`approvals-auto-review`, `.scratch/approvals-auto-review/spec.md`, not yet merged):

- what the user asked for runs;
- what nobody asked for becomes a card;
- the code floor applies on top: a command that deletes something or changes who has access
  through these logins is refused before Auto Review (`floor.command_clear`).

Atlas's keys and the user's connector tokens still never sit on the machine.

## Consequences

- Atlas starts a CLI's login itself, and gives the user Take over for the password, 2FA or device
  code a terminal asks for.
- A CLI login is for reads and work the user asked for directly, never to get around an action
  Atlas's own tools refused. Atlas's GitHub tools stay the first choice for GitHub writes.
- Mac commands are unchanged: a read-only box with no card.
- Each CLI keeps its settings beside its login, so the folder is also where one command could
  leave a program for later ones to run. The programs a setting names (pager, browser, editor,
  npm's script shell) are fixed by the variables each CLI reads before its settings; a saved
  alias still runs when typed by name. The folder is used only while it is the terminal's own and
  0700, since the browser's user owns `/data` and could swap another in.
