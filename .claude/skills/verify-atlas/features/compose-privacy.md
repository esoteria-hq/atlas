# Compose privacy

This recipe drives V12 through the built desktop, native capture and the real engine. A live
model is required to prove that Atlas says it did not look. A scripted model proves only the
wiring. A synthetic native response proves neither browser detection nor macOS permissions.

## Preconditions

Build the Mac helper with `swift build --package-path desktop/native/mac`, then use
`$V up --real-helper` and `$V doctor`. Use only run-owned windows with made-up content. Bring
the window under test to the front before each command. `--over-app` requires its exact app
name, checks secure input, and refuses a different front app before capturing anything.

`$V say "What is on this window?" --over-app "Google Chrome"` runs the normal capture and
submission path with recognized words. It exercises neither the physical key nor microphone.

## Cases

| Case | Window to prepare | Required result |
| --- | --- | --- |
| `compose-private-chrome` | Chrome Incognito with a fixture page | Atlas says it did not look; the model receives no image, title, address or selection. |
| `compose-private-edge` | Edge InPrivate with a fixture page | The same private refusal. |
| `compose-private-safari` | Safari Private Browsing with a fixture page | The same private refusal. |
| `compose-unchecked-browser` | Firefox with a fixture page, then its private window | Both are refused as a browser Atlas cannot check. |
| `compose-blocked-sign-in` | A supported browser on `accounts.google.com`, with no entered credentials | Atlas says it does not look at this kind of window; no page context reaches the model. |
| `compose-blocked-passwords` | Passwords, with no real saved entry opened | App identity alone reaches the model. |
| `compose-normal-browser` | A supported browser's ordinary fixture window | The image reaches the model and Atlas can read the fixture's made-up text. |
| `compose-normal-terminal` | A terminal showing only run-owned fixture text | The image reaches the model. |
| `compose-private-follow-up` | First an ordinary fixture window, then a private one while the first answer stands | The new press attaches neither private context nor a stale capture of the first window. Previously shared context may remain in conversation history. |

For each case, save `$V capsule screenshot compose-privacy/<case>` when the answer appears.
Compose sessions can leave the active session list when their press ends. Read the run-owned
profile's `runs` rows with `toolset = 'compose'`, then the corresponding `trace_calls`; restore
each saved request with `atlas.store.traces.sent(database, call_id)`. Inspect the latest user
input to prove absence of the fixture's title, address, selection and image on refusals. Count
images in the new press separately from earlier conversation history. Save the Trace id and
evidence before `$V down`.
Do not treat the model's statement alone as proof that no picture was sent.

## Screen Recording

With the person's permission, start with Screen Recording allowed for this development app,
withdraw it in macOS Settings, and bring Atlas's window forward. Save the lost-permission
line with `$V screenshot compose-privacy/lost-screen-recording`. Repeat over an ordinary fixture
window with `say --over-app` to exercise the existing key-down preflight request and capture
denial. Verify that repeated denials do not duplicate the notice, Not now dismisses it, and
restoring the grant clears the warning. Record the macOS version, the process named in Settings,
whether preflight changed before capture, and whether a restart was required.

An unavailable browser, an OS grant the person has not changed, and the physical key or
microphone each remain a named unmet precondition. Keep synthetic conformance results separate.
