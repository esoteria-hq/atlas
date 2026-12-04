// Puts a take's text where the rep was typing, or on the clipboard when that isn't safe.
import type { TakeOutcome } from "../../contract/generated";
import type { CapsuleView } from "../../preload/bridge";
import { pcKeyNames } from "../../shared/keys";
import type { ClipboardPort, DictateHelper } from "./take";

/** Null means neither insertion nor copying succeeded; the caller must keep the words. */
export type Delivery =
  { outcome: TakeOutcome; notice?: string } | { outcome: null; notice: string };

/** The keys that paste on the rep's computer, as the notices name them. */
export type PasteKey = "⌘V" | "Ctrl+V";

/** The paste key as this computer's keyboard names it (`pcKeyNames`). */
export const pasteKeyFor = (platform: string): PasteKey => (pcKeyNames(platform) ? "Ctrl+V" : "⌘V");

/** Copied because Atlas may not type yet (Accessibility off): `Allow typing` fixes it (P8). */
export const NO_ACCESSIBILITY = "Copied. Atlas can't type here yet.";

/** The words for text left on the clipboard for the user to paste: the done beat's (P4). */
export const copiedWords = (paste: PasteKey): string => `Copied. Press ${paste}.`;

/** What delivery says when it couldn't type (P8): eight words at most. */
export const deliveryNotices = (paste: PasteKey) => ({
  copied: copiedWords(paste),
  noAccessibility: NO_ACCESSIBILITY,
  elevated: "Copied. Windows won't let Atlas type here.",
});

/** The target app reads the clipboard some time after ⌘V lands, so the restore waits. */
const PASTE_SETTLE_MS = 300;

/**
 * Types through Accessibility, else pastes and gives the rep their clipboard back. Leaves the
 * text on the clipboard instead when the front app changed since `appAtStart` (the key went
 * down there) or Atlas may not type at all. Notices name `paste`, the computer's paste keys.
 * A string target adds native destination checks; null permits copying only. Errors settle
 * as a clipboard result or null outcome, including failed snapshot/read/write operations.
 * A null return cancels delivery before another side effect when active() becomes false.
 */
export async function deliver({
  text,
  appAtStart,
  helper,
  clipboard,
  paste = "⌘V",
  target,
  active,
}: {
  text: string;
  appAtStart: string | null;
  helper: DictateHelper;
  clipboard: ClipboardPort;
  paste?: PasteKey;
  target?: string | null;
  active(): boolean;
}): Promise<Delivery | null> {
  const NOTICES = deliveryNotices(paste);
  const leaveOnClipboard = async (notice: string): Promise<Delivery | null> => {
    if (!active()) return null;
    try {
      await clipboard.writeText(text);
      return { outcome: "left_on_clipboard", notice };
    } catch {
      return { outcome: null, notice: "Couldn't insert or copy. Your words are kept here." };
    }
  };
  try {
    if (!active()) return null;
    if (target === null || (await helper.frontmost()).app !== appAtStart)
      return leaveOnClipboard(NOTICES.copied);
    if (!active()) return null;
    const inserted = await helper.insertText({ text, target });
    if (!active()) return null;
    if (inserted === "typed") return { outcome: "typed" };
    if (inserted === "accessibility_denied") return leaveOnClipboard(NOTICES.noAccessibility);
    if (inserted === "elevated_window") return leaveOnClipboard(NOTICES.elevated);
    if (inserted === "target_changed") return leaveOnClipboard(NOTICES.copied);

    // Accessibility sees no focused field in many Electron apps that do have one: paste anyway,
    // and keep the text on the clipboard in case there really was none.
    const keep = inserted === "no_focused_field";
    const saved = keep ? undefined : await clipboard.snapshot();
    if (!active()) return null;
    await clipboard.writeText(text);
    if (!active()) return null;
    if (!(await helper.paste(target))) return leaveOnClipboard(NOTICES.copied);
    if (keep) return { outcome: "pasted" };
    setTimeout(() => {
      // The rep may have copied something new meanwhile; only undo our own write.
      void clipboard
        .readText()
        .then((now) => (now === text ? clipboard.restore(saved) : undefined))
        .catch(() => undefined);
    }, PASTE_SETTLE_MS);
    return { outcome: "pasted" };
  } catch {
    return leaveOnClipboard(NOTICES.copied);
  }
}

/** What the capsule says once text went where the user was (P4): the check alone when it was
 * typed or pasted; `Copied. Press ⌘V.` beside it when it was left on the clipboard for them; else
 * the notice saying why it couldn't be typed. */
export function deliveredView(
  delivery: { outcome: string; notice?: string },
  paste: PasteKey,
): CapsuleView {
  if (!delivery.notice) return { kind: "done", words: null };
  if (delivery.notice === copiedWords(paste)) return { kind: "done", words: delivery.notice };
  // Atlas may not type yet: the key that lets it (P8).
  if (delivery.notice === NO_ACCESSIBILITY)
    return {
      kind: "notice",
      text: delivery.notice,
      act: { label: "Allow typing", does: "typing-settings" },
    };
  return { kind: "notice", text: delivery.notice };
}
