# What a Compose press heard waits for the user's Send

A press's words no longer go anywhere as the user's own the moment the key is let go. The capsule
shows them first, as typed text not yet sent: `Send` sends them, Esc or `✕` drops them, and a new
press says them again. `Send` is a click: the capsule never takes Return from the user's apps
(`tests/main/capsule-place.test.ts`), where a Return meant for what they are typing would send
words they never checked. Over Atlas's window that is any words that would go into the
window as the user's (the open chat, a question Atlas waits on, the page's ask, a new chat); over
another app, the request Compose would send Atlas. Once sent they go exactly as before.

A transcript is right most of the time and wrong in ways the user only sees once Atlas has acted
on it: a chat opened on a misheard question, a run started on the wrong words. One look and one
click is the cheapest check there is, and it is the user's.

A card's word and a page's phrase are not held. The window acts on them itself, and each already
waits out its own Undo on the card or the page ("Heard “Add it”. Adding the routine in 5 s"), or is
a click-only card that a spoken word never decides. Holding them too would ask twice.

This amends `2026-10-14-inside-atlas-compose-works-the-page.md`: "Anything else goes into the
window itself" now reads "goes into the window once the user sends it".

The window decides what the words are, as before (`app/shell/heard.ts`), and answers `review`
where it would have put them in; main shows them (`review` in the capsule, `review` in the press's
phases) and hands them back `confirmed`, which the window then puts in as they are, without
reading them again.

## Considered Options

- Put the words in the window's own box (the chat's composer) for the user to send there: rejected,
  because over another app there is no box, and the capsule is where the user's eyes are for both.
- Hold card words too: rejected; they have their own Undo, and holding them would make a spoken yes
  a click.
- A short countdown that sends unless stopped: rejected; it sends unchecked words whenever the user
  looks away, which is what this rule is for.
- Return as the Send key, taken from every app while words wait: rejected for now; the capsule's
  keys are Esc, Tab and ⌘J only, and a Return typed into another app would send.
