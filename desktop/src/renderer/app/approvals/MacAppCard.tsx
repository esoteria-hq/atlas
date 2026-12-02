// An app permission card (`mac_app.use`): Atlas asks before it first uses an app on the user's
// Mac in a request, Grok Bot's "use-app" card in Atlas's look. "Let Atlas use Numbers on your
// Mac?" (the engine's title) over "Atlas can see Numbers and click and type in it", and on the left
// of its keys that Allow lasts the request; its keys are the shared held-action keys (`CardKeys`):
// Don't allow, Always allow (a click only, kept and removable in Settings → Auto-review) and
// Allow. Settled, its line reads Allowed, Always allowed or Not allowed (the engine's words).

export const LASTS_THE_REQUEST = "Allow lasts for this request.";

/** The tiny note on the left of the key row. */
export function LastsTheRequest() {
  return <span className="text-faint text-ink-3">{LASTS_THE_REQUEST}</span>;
}
