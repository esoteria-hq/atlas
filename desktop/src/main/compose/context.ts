// The native capture kept beside a Compose press, and the context sent to the engine.
import type { ComposePicture, ComposeScreen } from "../../contract/generated";
import { onlyTheName } from "./never-look";
import type { Bounds } from "./capture-ring";

/** What the helper's `capture` saw; a field absent is unknown. `noImage` says why no picture;
 * `bounds`, with a picture, where the photographed window is. */
export interface Capture {
  /** Opaque native identity of the captured destination; kept on this computer. */
  target?: string;
  /** Context identity for a guarded highlight read, even when the field cannot accept insertion. */
  selectionTarget?: string;
  app?: string;
  /** The app's bundle id, when the helper knows it: kept on this computer, never sent. */
  bundleId?: string;
  /** A never-look page's host (its address is dropped), for its row's words only: kept on this
   * computer, never sent (REVIEW-1-3 F1). */
  host?: string;
  title?: string;
  url?: string;
  selection?: string;
  image?: ComposePicture;
  bounds?: Bounds;
  noImage?: string;
}

/** The capture as compose.submit takes it: what isn't known is null. */
export function screenOf(shown: Capture): ComposeScreen {
  const capture = onlyTheName(shown);
  return {
    app: capture.app ?? null,
    title: capture.title ?? null,
    url: capture.url ?? null,
    selection: capture.selection ?? null,
    image: capture.image ?? null,
    unseen:
      capture.noImage === "private_window" || capture.noImage === "unchecked_browser"
        ? "private"
        : capture.noImage === "blocked_app"
          ? "never_look"
          : null,
  };
}
