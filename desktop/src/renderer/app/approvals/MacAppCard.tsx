// An app permission card (`mac_app.use`): Atlas asks before it first uses an app on the user's Mac.

export const LASTS_THE_REQUEST = "Allow lasts for this request.";

export function LastsTheRequest() {
  return <p className="m-0 text-meta text-ink-3">{LASTS_THE_REQUEST}</p>;
}
