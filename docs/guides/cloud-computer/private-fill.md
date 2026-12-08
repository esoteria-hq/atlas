# Credential checks and the Private fill

The credential checks before snapshots, pictures and evidence (`credentials.py`) and their retries, the Private fill (`/browser/fill-private`, held fills, hidden answers, its preflight) and a one-time card's checkout. Moved from `cloud_computer/AGENTS.md`.

- `credentials.py` checks revealed/custom credential fields, frame and shadow surfaces before snapshots, pictures or action evidence. Public cross-origin widgets are inspected through isolated Chrome worlds; DOM frame identities include process-isolated targets absent from the page frame tree. Remote iframe sessions are reused across passes and detached when removed, while every live frame and every live closed shadow root is walked and inspected concurrently from scratch on every pass (never cached across rounds) until a post-inspection walk confirms every live document `(session_id, frame_id, loader_id)` and every live closed shadow root `(session_id, backendNodeId)` was checked in that same pass, within the check's deadline. Ordinary public text and buttons are not credential fields, nor are hidden inputs (a page's own authenticity_token or timestamp_secret, which no one types). Inspectable closed roots are audited through isolated Chrome objects, including nested open roots; named public controls use the ordinary credential identity rules, while credential controls, unclassified filled controls and unverifiable surfaces fail closed. Privacy audits have a total deadline and never return partial content. Pixel input still refuses closed roots. Refusals distinguish filled sensitive fields from fixed, value-free inspection-failure reasons; an unverifiable widget does not establish a sign-in requirement. Pixel input retains stricter guards. Raw credentials and screenshots never enter logs or model history. Chrome password saving is disabled.

- `private_fill.py` is the one path a private value (a saved password, a Secure Form code, a
  one-time card) takes into a page; `browser_private_input.py` runs it for the browser.
  `/browser/fill-private` (`contracts_private_fill.py`: values are SecretStr, a refused body is
  answered by where it's wrong, never with its values) takes an `origin` and fields, each an id, a
  target (snapshot `ref`, CSS `selector` or visible `label`), a kind (the Secure Form's: username,
  password, otp, card_number, expiry, security_code, other_secret, plain) and a value. A page not
  on that origin is refused (409), nothing typed. A password goes only into an
  `input[type=password]`, and no other secret into a textarea or a search box, whose words a page
  shows or sends on; the kind is checked as the field is found and again just before typing.
  Every step of a fill or preflight (finding, marking, focusing just before typing, checking,
  emptying) first checks, in the same script, that the top page's `location.origin` is still the
  fill's (`UnloggedPage(site=)`; a page's script can't redefine `location`): a page that loaded
  another site's document since gets nothing more, and each field not filled yet is refused
  `left_site` (a preflight answers 409). Each field is found in the page, its open shadow roots and
  same-origin frames, marked `data-secret` and typed straight over Chrome's protocol
  (`UnloggedPage`), inside the same site-checked script that focuses and selects the field
  (`_TYPE`: a cancellable beforeinput, then `execCommand('insertText')`), never as Chrome input
  (`Input.insertText`, a key) aimed at whatever holds the focus, which a frame of another site,
  in its own process, can take between two steps. The value stays in the field for the site. `held_fills.py` keeps, per Chrome
  session (`ReadySession.held_fills`), one record per page a fill typed in: its values, and the
  elements by Chrome target and backend node (`UnloggedPage.backend_node`), never by an attribute
  the page could set. While any page has a record, or a fill is typing, Chrome's protocol log
  records are dropped; a record goes when a privacy check finds that page clear or Chrome closes,
  so the values, the hush and the admitted elements always go together. Clear means no protected
  field holds a value and no secret the record holds (any kind but username and plain) is still in
  the page's address, markup, text or fields, looked for in an isolated world (`credentials._SHOWS`;
  a value under four characters only as a whole field or address parameter, digits however they
  are grouped): a form sent by GET carries a password into the next address, a page may echo it,
  or swap in an unmarked field holding it. While one may still be shown, text reads hide it and
  every stricter check (a picture, a pointer action) refuses. A privacy check
  with `admit_own_fills` (page reads, searches, dropdowns, waits, an action's preflight and its
  evidence's check after the look) passes a page whose only filled protected
  fields are those elements, resolved into the check's own isolated world on the page's own
  session; any other filled field still refuses, and so do pictures, PDFs and Hand
  back. `answer_hiding.py`, the outermost middleware, replaces every held value (4 characters or
  more, as written, as JSON and a web address write it, and a number of 4 digits or more however
  spaces or dashes group it; from every browser: `Browsers.held_fill_values`) in each JSON answer
  while any page may hold one, and a snapshot leaves out the live value of each element a fill
  typed in (`HeldFills.typed_in`), however short, as browser-use shows an input's value unless
  its type or autocomplete marks it private; the page view and action evidence show such an
  element, and any password or payment field, as `"<redacted>"` while it holds anything and with
  no value when empty, asked of the page by length alone (`credential_fields.HOLDS`), so the
  page reads with them hidden and the site's own Sign in can be clicked; typing into such a field,
  or a key on it, still refuses. Take over disowns the task's fills (`suspend_dialogs`), so a field
  the user then types in is refused as before; a check that finds the page clear forgets them
  (`docs/adr/2026-10-29-a-page-holding-only-atlas-fills-can-be-read-hidden-and-submitted.md`).
  Only a receipt comes back: per field filled, refused (`closed_shadow_root`
  or `other_site_frame`, searched for in closed roots and other sites' frames without typing there;
  `not_a_field`, `not_a_password_field`, `not_for_secrets`, `one_line`, `not_taken`, `left_site`),
  or missing. Once anything may be typed, the value is recorded in `held_fills` (its answers hide
  it, the protocol log stays dropped) whether or not the field takes it; a value a field didn't
  take (`not_taken`) is taken out of that field and every other field that changed since just
  before typing (`_BEFORE`/`_UNDO`: a code widget spreading digits over a box each, a page copying
  it elsewhere). Nothing is clicked; `submit_after_fill`, allowed for a single `otp`
  field only (a lone password or security code pressed in would submit a form half made), presses
  Enter in it when it is one line and the code landed. `/browser/fill-private/preflight` (a Secure
  Form's check before it is shown) takes the same origin and targets and kinds with no values,
  finds each field the same way and types nothing:
  per field `reachable` (with `one_line`), `refused` with the same reason and words, or `missing`.

- Payment card fields (number, expiry, security code) are credential surfaces too. `checkout.py`
  alone types a one-time card (`/browser/fill-and-pay`), through `private_fill.type_in`: it checks
  the recorded pay button's evidence digest again, finds the card fields in the page, open shadow
  roots and same-origin frames, types them hushed, clicks pay, reads the site's outcome and empties
  every card field before the page is read (a card, unlike a password, is never left for a submit
  the model makes). Every step until pay is clicked checks the page is still on the checkout's site
  (`UnloggedPage(site=)`, the page's origin as payment begins); a page that left it gets nothing
  more typed and nothing paid (take_over, `checkout.LEFT_SITE`), while the outcome is read on
  whatever site the checkout lands. No card fields, a changed page, an unsupported cross-origin
  card checkout, or a surface the credential check can't verify answers take_over with nothing
  typed. The card never
  reaches a log, snapshot, evidence or picture. The picture of the page afterwards passes the
  strict picture check first (`Browser.check_capture`); a page still holding anything the
  private fill typed (a one-time code) comes back without one.

Loading widgets can replace a Chrome frame or execution context during credential inspection.
An inspection exception retries the complete frame/document audit at most four times with
0.5/1/1.5-second backoff. Known sensitive input and known unverifiable surfaces refuse
immediately. Exhausted inspection still refuses; partial checks never authorize capture.
DOM results, ordinary pictures and action evidence recheck protection after capture before
returning content to the caller.
Frames still being parsed are retried, not certified as empty; a parsed frame whose images or
frames are still loading is checked as it stands. Remote iframe targets are explicitly
attached and inspected in their own session because Chrome context IDs are target-local.
Exhaustion selects a fixed loading/frame-change/missing-document message from an explicit
allowlist; arbitrary exception text never enters the refusal.
Action evidence and FindPageElements omit hidden form inputs, whose site-owned authentication
tokens never belong in model-facing field values. Drag evidence binds both the source and drop destination, and
refuses a changed endpoint before input.
Action evidence includes explicit HTML/ARIA label relationships, control type/state and a
fieldset/radiogroup name. This identifies billing-view controls without inventing an effect or
granting authority; unlabeled targets still require inspection and all digest fences remain.
Page snapshots append bounded, visible main-document strikethrough annotations from
`page_calls.py`, before the post-capture privacy check. A crossed-out comparison amount must
not silently become another current price when HTML/CSS formatting is flattened.
