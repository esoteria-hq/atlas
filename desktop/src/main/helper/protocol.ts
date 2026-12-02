// The atlas-helper wire shapes (native/contract.md): replies, failure codes, key and focus events.

export type HelperReply = { ok: true; [field: string]: unknown } | { ok: false; error: string };

/** A key the helper's tap follows: fn (Right Ctrl) for Dictate, the Compose chord. */
export type HotKey = "dictate" | "compose";

/** `atNs`: when the key went down or up, on the helper's clock (`clock`), when it said. */
export type KeyEvent =
  | { event: `${HotKey}.down`; atNs?: number }
  | { event: `${HotKey}.taint` }
  | { event: `${HotKey}.up`; clean: boolean; atNs?: number }
  /** A mouse button went down, at global screen points (top-left origin). */
  | { event: "click"; x: number; y: number };

/** The user moved to another app, window or tab (after `watch-focus`, Mac). Optional fields are
 * left out when the helper doesn't know them. */
export type FocusEvent =
  | { event: "focus.app"; app: string; pid: number; bundle_id?: string }
  | { event: "focus.window" | "focus.title"; pid: number; title?: string };
