// The native capture kept beside a Compose press, and the context sent to the engine.
import type { ComposePicture, ComposeScreen, ComposeWindow } from "../../contract/generated";
import { onlyTheName } from "./never-look";
import type { Bounds } from "./capture-ring";

/** The native photograph of the front window, or why no picture was taken. */
export type CapturePicture =
  | { kind: "image"; image: ComposePicture; bounds?: Bounds; frontWindow?: ComposeWindow }
  | { kind: "none"; reason: string };

/** Opaque native destination identities kept on this computer, never sent. */
export interface CaptureTargets {
  /** Opaque native identity of the captured destination; kept on this computer. */
  insert?: string;
  /** Context identity for a guarded highlight read, even when the field cannot accept insertion. */
  selection?: string;
}

/** What the front window shows: title, URL, highlight, or a never-look page's host. */
export interface CapturePage {
  title?: string;
  url?: string;
  selection?: string;
  /** A never-look page's host (its address is dropped), for its row's words only: kept on this
   * computer, never sent. */
  host?: string;
}

/** What the helper's `capture` saw; a field absent is unknown. */
export interface Capture {
  app?: string;
  /** Used for local privacy checks. Only a fresh Mac photo may send it in front_window. */
  bundleId?: string;
  page?: CapturePage;
  targets?: CaptureTargets;
  picture?: CapturePicture;
}

/** The capture as compose.submit takes it: what isn't known is null. */
export function screenOf(shown: Capture): ComposeScreen {
  const capture = onlyTheName(shown);
  const picture = capture.picture;
  const noImage = picture?.kind === "none" ? picture.reason : undefined;
  return {
    app: capture.app ?? null,
    title: capture.page?.title ?? null,
    url: capture.page?.url ?? null,
    selection: capture.page?.selection ?? null,
    image: picture?.kind === "image" ? picture.image : null,
    unseen:
      noImage === "private_window" || noImage === "unchecked_browser"
        ? "private"
        : noImage === "blocked_app"
          ? "never_look"
          : null,
  };
}
