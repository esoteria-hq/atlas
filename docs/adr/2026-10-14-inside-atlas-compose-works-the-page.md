# Inside Atlas, Compose works the page and answers in the window

When Atlas's own window is in front, the Compose key no longer asks about a picture of it. The
window tells Atlas which page is open, which card is lit and which say phrases show. Words that
match a say phrase do what clicking it does. Card words act on the lit card. Anything else goes
into the window itself: the open chat, the page ask, or a new chat that knows what was on screen.
The brand v5 design quotes a phrase to say on every screen. Old Atlas worked the page the same way
(its ADR-1822). A capsule answer about a screenshot of Atlas guessed at what the rep meant and
was gone once the capsule closed. Over every other app Compose is unchanged.

This supersedes "It never presses anything in Atlas" in `.scratch/compose/spec.md`, and the
brand v5 spec's story 23 (other words run as an ordinary press about the page).

Amended 2026-11-12 (FIX-SPEC-PILL-2 P-R199): one surface holds the words when Atlas's window is in
front. An answer alone in the capsule no longer holds the key there: the window takes it and the
answer leaves at that press. Questions in the capsule keep it, and the window then prints no say
line; a drafted card waiting in the capsule leaves when Atlas's window takes focus (it waits in
Needs you).

## Considered Options

- Keep the screenshot and answer in the capsule: rejected, because the model has to guess
  Atlas's own UI from pixels, can't press anything, and the answer isn't kept.
- Card words only (brand v5 as built): rejected, because every other phrase the app quotes would
  look like a voice command that doesn't work.
- Let the model pick any action in the window (old Atlas's `⟦ui:…⟧` frames): rejected, because
  a fixed list of the phrases on screen, matched or refused, can't press something the rep
  can't see.
