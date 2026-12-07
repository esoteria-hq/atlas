# Browser input

Typing and pointing like a person (`human_input.py`), pixel observations and clicks (`browser_pixels.py`), field edits, structured input references, click modes, `checked`, `/browser/select`, held presses, and the canvas, range and slider paths. Moved from `cloud_computer/AGENTS.md`.

- `human_input.py` types and points like a person: `browser_forms.edit_field`
  types one key at a time (held 60-100 ms, 30-70 ms apart, scaled so a field takes at most 9 s,
  and once 9 s have passed by the clock the rest is inserted at once; a US keyboard's keys as key
  input, other characters and line breaks as inserted text, never Enter; date, time, colour and
  range controls still set whole by browser-use). Before the first key, every four keys and
  before each space it checks the field still has the focus and the user hasn't taken over, and
  stops there (NotAllowed or RepTookOver) if not. Every press, hold and drag start first glides
  the pointer there from where it last was on that page, in 8 to 24 moves 8-18 ms apart, each
  on the part of the page that is seen (a move off it reaches no site)
  (`Pointer.glide`; `browser_interactions.glide_onto` before an ordinary click and the checkout's
  pay click, `glide_onto_object` before a parked send's click), the checks before the press
  running after the glide: a target the glide moved is followed twice at most
  (`click_sequence`'s `aim`, `glide_onto`), and one covered or off screen, before the glide or
  after it, is refused (`COVERED`), an ordinary click included, never sent as browser-use's
  script click (only a framed target, where there is no point, clicks as browser-use clicks it);
  `glide_onto` and `glide_onto_object` rest the pointer 200-300 ms before their check
  (`REST_BEFORE_PRESS`), so a hover menu opening a moment later shows first; a drag's source and
  drop target are checked again; a parked Send is checked again after that rest (moved or
  covered: "changed", not clicked; one in a same-site frame has no point and clicks as before),
  with the parked page's fields and control, then once more just before the service's own press
  at that point (`aimed_at_object`); anything failing before the press answers "changed" with
  the draft kept, and any outcome but sent hands the front back to the task's tab (a tab behind
  runs throttled); the checkout's site is checked again. The checkout's pay and ordinary clicks
  still go as browser-use clicks them, after the rest. `run_code/worker.mjs` types and glides
  the same way, at the pace `browser_run_code` sends it from `human_input`, for `fill`, `type`/`pressSequentially`, `keyboard.type` (a Tab inserted, never
  pressed; the field's focus and Take over checked before the first key, every four keys and
  before each space), locator clicks (Playwright's own hit test), clicks at a point (refused when
  the glide left something else there) and `dragTo` (a glide to the source first); before each
  press, key, option chosen, field cleared or set whole, and each check, it asks the service
  whether the user took over (`browser_run_code`), and a worker still going a second after Take
  over is ended. Typing stopped by Take over asks Atlas to tell the user how many characters went
  in. The private fill and card fill still type whole.

- `browser_pixels.py` owns the guarded capture/evidence workflow and one-use browser observations,
  valid for thirty seconds. `browser_pixel_routes.py` registers their task-owned HTTP routes. Pixel clicks
  bind to the task execution, control epoch, tab/document, viewport/scroll and screenshot digest;
  driver input invalidates the receipt. `browser_reading.py` captures verified unscaled viewports. `visual_target.py` binds their
  evidence to the live main-page/open-root backend node; `browser_visual_inputs.py` owns
  visual hover/right/double/modifier clicks, causal new-tab following and pointer release.
  Plain clicks retain browser-use coordinate safety checks. Every rich press checks the
  original node, viewport, privacy and task/control authority; a new descendant is not an
  equivalent target. Partial multi-clicks return uncertainty without replay. Sign-in pages,
  unverifiable credential surfaces and unsupported zoom refuse capture; a challenge page is
  captured, so Atlas can try its puzzle or picture before Take over; pixel input inside frames refuses. Live pixel target/form evidence is
  checked again before dispatch, under the same account writer lock and LinkedIn pacing.
  `/browser/crop` reads a bounded unscaled region of the original observation under the same
  capture checks. It preserves viewport dimensions/offset, never renews the thirty-second
  receipt and does not consume its click. No screenshot is written to ordinary history.

Browser field edits return bounded accepted-value, mismatch and autocomplete feedback after
the ordinary privacy audit. Explicit append puts the caret at the end; default editing replaces.
Multiline content uses text insertion, never Enter key events; one-line fields refuse line breaks.
`browser_forms.py` owns this part of the existing driver, with guarded HTTP regressions.

Structured input references resolve only from the captured selector map and must still name a
connected node in the current target. An absent reference never triggers a silent DOM refresh
or rematch. Observe again to obtain new references; process-isolated frame references refuse
until the guarded driver supports target-local actions there.

`/browser/click` also supports hover, double/right click and modifier keys. These modes use
checked, uncovered main-page/open-root coordinates, refresh hit testing after hover, and
recheck scope/control before pressing. Buttons release on cancellation; modifier bits do not
leave keys held. Ordinary single clicks retain SDK validation and download feedback. Browser
lifecycle tab creation and live tab metadata now live with `browser_session_state.py`.

An optional `checked` on an ordinary unmodified click requests desired native/ARIA checkbox,
switch or radio state. Already correct controls are not clicked. Disabled/mixed/unsupported
controls and direct radio unchecking refuse before input. `browser_forms.py` verifies the
original control again inside the guarded final observation and reports mismatch or unavailable
verification without another click. This feedback uses the same post-read privacy audit as text.

`/browser/select` accepts exactly one `option` or a desired `options` list. The latter requires
an enabled native multiselect, validates every choice before changing any and supports empty
lists to clear. Exact values take precedence over unique labels; ambiguous/disabled/missing
choices refuse without partial selection. Final guarded `control.selected` feedback verifies
the original control without corrective input. Upload staging now has a separate owner in
`browser_uploads.py`, retaining protected file reads and immutable temporary copies.

Element and pixel clicks take mode `hold` with `hold_ms` (100–10,000): the press is checked
like a click's, the button stays down that long while control is checked every 0.1 s, and a
refusal mid-hold lets go at once with an uncertain outcome (`pointer_events.click_sequence`).

`browser_visual_inputs.py` also owns typed atomic canvas/native-range/ARIA-slider paths
(2–32 viewport points, 0.05–3 seconds of movement pacing, within the existing operation budget).
`gesture_target.py` binds the original control and a narrow stationary track for moving ARIA
thumbs. Expected thumb translation/value updates preserve shape, cross-axis position, orientation,
range/action and track geometry. Every point retains its original document/privacy/authority.
`visual_world.py` verifies native physical hits and composed ancestry in an isolated realm,
rejecting unrelated controls and page-forged DOM methods; bounded shielded object-group cleanup
releases all handles. `visual_target.py` owns the original node's evidence and semantics.
Chrome protocol node type and box identify native range controls independently of page-owned
JavaScript classifiers. Native hover paint may change only while its verified action facts and
geometry remain fixed; this never renews the original receipt. Opaque canvas changes still
require a fresh observation. `pointer_events.py` owns shared operation-local pointer state and
shielded release for rich clicks, existing element drags and new paths. Cleanup emits no later
movement. Partial/lost effects remain uncertain and are never replayed. `/browser/drag-pixel`
retains the account writer lock, execution/control fences and LinkedIn pacing. No generic
JavaScript, bare mouse-down or arbitrary request operation is exposed.
