# A page holding only what Atlas filled can be read, hidden, and submitted

The cloud computer's privacy check refused every read, picture and action on a page with a filled
password or code field, so that nothing the user typed could reach the model. Once the service
itself typed a saved login (`/browser/fill-private`), that same check refused the click on the
site's own Sign in button, and a two-field login could never be submitted.

The service now records each field it typed in by Chrome target and backend node, Chrome's own
name for the element, which a page's script can neither set nor move. A privacy check for a text
read or an action admits a page whose only filled protected fields are those elements; any other
filled field still refuses. While a page may hold such a value, the service takes it out of every
JSON answer, wherever in the page it came from. Pictures, PDFs, teaching and Hand back stay
strict, and typing into or pressing a key on such a field still refuses. Take over disowns the
fills, so a field the user then types in is protected as before.

## Considered options

- **Empty the fields before any read**, as checkout does with a card. Rejected: a password must
  stay in its field until the site's own submit, which the model makes.
- **Trust the `data-secret` marking the fill sets.** Rejected: the page can set or remove any
  attribute; only Chrome's node identity is out of its reach.
- **Let the fill click submit itself.** Rejected: filling is never approval to submit; the click
  follows its normal rules (spec, The Secure Form).
- **Redact pictures too.** Rejected for now: a picture shows a username in plain text, and
  covering fields in pixels is fragile. Pictures refuse until the page submits or leaves.

## Consequences

- A value shorter than four characters isn't taken out of an answer's text (it would hide ordinary
  words), but a snapshot never shows the live value of a field the service typed in, however short
  (a three-digit security code). Longer values are hidden as JSON and web addresses write them too,
  and a number however a page groups its digits.
- The service holds a typed value in memory until a privacy check finds its page clear or its
  Chrome closes: no longer than the page itself may hold it. A page is clear only once no secret
  value is anywhere in its address, markup, text or fields too, since a form sent by GET carries
  it into the next address and a page may echo it; until then its pictures refuse. A username
  alone doesn't keep it, as signed-in pages show the account's name.
- Spec: `docs/specs/2026-10-29-cloud-computer.md` (The Vault, The Secure Form).
