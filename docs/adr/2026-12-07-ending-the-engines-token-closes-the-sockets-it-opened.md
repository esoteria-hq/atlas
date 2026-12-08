# Ending the engine's token closes the sockets it opened

Status: accepted (2026-12-07).

On an engine no gateway fronts, Sign out (`POST /account/sign-out`, `atlas/api/auth.py`) deletes
the profile's token hash. The token check runs only when a request or socket arrives, so a socket
already open kept working: a chat it sent after the token ended was stored. Every computer
`atlas connect` set up shares that one token, so the user signing out expects all of them to stop
at once.

**The token check keeps the sockets it let in.** `RequireProfileToken` hands each WebSocket it
accepts to `OpenSockets`, which wraps that socket's receive and send. Ending the token closes each
one with 1008 (policy violation) and drops anything it would still send; the client's answer to
the close, or any message it sends first, ends the socket unread. Receiving stays a plain await:
racing each receive against the token ending put two tasks and a turn of the event loop before
every message, and the chat socket's answers then went out of order under load. The client dials
again and is refused (401), and the desktop shows Signed out. Only sockets carry the token past the
check: shares, admin links and providers' event deliveries are plain web requests that check
themselves.

The desktop lets only a 401 (the key refused) outweigh a socket that still looks open. A 403 or the
gateway's wrong-token 429 can answer while the key still works, so it signs out only a computer
with no socket open.

A Device's line closed this way is signed out like one the gateway ends: its Mac route switch is
kept as off until its next hello says it again.

`atlas setup` replacing the token runs in its own process and closes nothing: an app on the old
token keeps its open sockets until they drop, and is refused when it dials again. Its words say
so; closing those sockets from setup is left for later.

One task per socket starts with no owner (`scripts/check_background_tasks.py`'s `EXCEPTIONS`): the
close a socket gets when its token ends, cancelled when the socket's app returns, so it ends with
its socket.

A profile the gateway serves has nothing of its own to end: it answers `signed_out: 0`, so a
computer on a shared key that reaches it isn't told its Sign out failed.

## 2026-12-08: the self-hosted app shows Sign out, and signs back in with no Terminal

Google's CASA review asks for a sign-out the user can reach that ends the session on the server and
clears what the client keeps. Settings › Account hid Sign out for every self-hosted Atlas; it now
shows it. The hiding also caused a bug: a computer that came back with `atlas setup` (which writes
`self_hosted`) lost the button after Check again.

**The confirm says who is cut off, what goes, and the way back.** Every window on the key stops at
once, this one and any on another computer connected with a code.

**Signing out of another computer's Atlas leaves this Mac's own Atlas signed in.** While the app
uses another computer's Atlas, this computer's own key waits in `client-here.json`. `atlas connect`
never makes a key, so that key is the one every computer it set up for this Mac's Atlas uses, and
ending it would sign all of them out, with `atlas setup` in Terminal the only way back. The session
the user signs out of is the one with the other computer, so Sign out deletes the key from that
file and nothing more: the key never leaves this Mac, and this Mac's Atlas keeps taking it from
the computers that share it. The confirm doesn't mention it. For the review: "The key for the
engine on this Mac belongs to that engine and the devices it set up; signing out of another
computer's Atlas removes this app's copy of it from disk." Coming back to this Mac's own Atlas
(Use this Mac) then finds it signed out, and Sign in on this Mac won't replace a key others use,
so the way back is `atlas setup`, which signs those computers out.

**A meeting being recorded is saved first.** Before the key ends, a meeting still recording stops,
quietly as a quit does, and it and every recording waiting go to the user's Atlas, for up to two
minutes (`sendMeetingsBeforeSignOut`); a send still going then is cut off. The confirm says so: "A
meeting still recording stops and is saved to your Atlas first, with any recording waiting to be
sent; one that can't be sent is deleted." Ending the key first left the take's upload refused and
its folder deleted.

**Only a Sign out pressed here empties this computer.** That Sign out deletes the Glances and
whatever recordings couldn't be sent, empties the browser's storage whole, and deletes the
desktop's log and crash reports. Each part goes whatever became of the others; Signed out names
any that couldn't, with Try deleting again, and opens Atlas again once a try deletes them all. A key refused from elsewhere (another computer's Sign out, or `atlas setup` replacing the
key) forgets only what was typed here, as before: the user here didn't choose to wipe this
computer, and its log is what explains why it was signed out. Its waiting Glances and recordings
name the sign-in they were taken under, so no other sign-in sends them.

**Coding jobs stay.** `~/Atlas/coding-jobs/<job id>` holds a copy of the user's repository on the
job's Work branch, which the app pushes and opens a pull request from, and the job's record and
transcript beside it. That is the user's own work in a folder of theirs, not a session: the box
it runs in sees none of their sign-ins, and the folder holds no Atlas key. For the review: "Coding
jobs are the user's own code changes, kept in a folder in their home that they can open and
delete; they hold no credentials, and Sign out leaves them as it leaves the user's documents."

**Sign in on this computer.** On the Atlas this computer's installer set up (client.json's
`self_hosted` and address match the install folder's marker and port, `installedHere`), Signed out
offers Sign in on this Mac. Main runs that Atlas's own `atlas setup --address <its address>`
(`main/self-hosting/sign-in-here.ts`), the same command the installer ran at the first launch,
which makes a new key, keeps its hash and writes client.json; the window reopens. It is safe for
the same reason the first launch is: the key is made by the user's own account writing files only
it can write. No engine route makes a key, so no web page and no other computer can ask for one;
main answers only Atlas's own page (`answer.ts`), and the website has no such bridge. Main makes a
key only while that Atlas refuses the app's (401) and the profile keeps no key's hash, as after a
Sign out (the installer's own rule), so it never replaces a key other computers still use; it
says signed in only once that Atlas takes the new key. Pressed while a Sign out here is still
forgetting, it waits, so a restart can't cut the forgetting short. Where it can't make a key, the
screen says to run `atlas setup`. For an Atlas on another computer the way back stays a connect code
from `atlas connect` there, which Signed out takes in place.

Proved in the Linux container (`verify-atlas up --self-hosted`, a stand-in install folder). Not
yet run on a Mac: the packaged app finding the installer's folder from its login environment, and
the engine under launchd taking the new key.

