// Puts a take's text where the user was typing, or on the clipboard when that isn't safe.
import type { TakeOutcome } from "../../contract/generated";
import type { CapsuleView } from "../../preload/bridge";
import { pcKeyNames } from "../../shared/keys";
import type { ClipboardPort, DictateHelper } from "./take";

/** Null means neither insertion nor copying succeeded; the caller must keep the words. */
export type Delivery =
  { outcome: TakeOutcome; notice?: string } | { outcome: null; notice: string };

export type PasteKey = "⌘V" | "Ctrl+V";

export const pasteKeyFor = (platform: string): PasteKey => (pcKeyNames(platform) ? "Ctrl+V" : "⌘V");

/** Copied because Atlas may not type yet (Accessibility off): `Allow typing` fixes it. */
export const NO_ACCESSIBILITY = "Copied. Atlas can't type here yet.";

export const copiedWords = (paste: PasteKey): string => `Copied. Press ${paste}.`;

/** What delivery says when it couldn't type: eight words at most. */
export const deliveryNotices = (paste: PasteKey) => ({
  copied: copiedWords(paste),
  noAccessibility: NO_ACCESSIBILITY,
  elevated: "Copied. Windows won't let Atlas type here.",
});

/** The target app reads the clipboard some time after ⌘V lands, so the restore waits. */
const PASTE_SETTLE_MS = 300;
/** Chromium browsers read the clipboard asynchronously across IPC; restoring at 300 ms can race
 * ahead of paste and insert the previous clipboard contents instead. */
const CHROMIUM_PASTE_SETTLE_MS = 1_200;
const CHROMIUM_APPS = new Set([
  "google chrome",
  "chromium",
  "brave browser",
  "arc",
  "microsoft edge",
  "vivaldi",
  "opera",
]);

function pasteSettleMs(app: string | null): number {
  return app !== null && CHROMIUM_APPS.has(app.trim().toLowerCase())
    ? CHROMIUM_PASTE_SETTLE_MS
    : PASTE_SETTLE_MS;
}

interface PendingRestore {
  timer: ReturnType<typeof setTimeout>;
  saved: unknown;
  text: string;
}

const pendingRestores = new WeakMap<ClipboardPort, PendingRestore>();

/** Apps where Accessibility insertion already fell back to a working clipboard paste, so later
 * takes in that app skip the ~200 ms AX readback failure and paste directly. */
const pastePreferredApps = new WeakMap<DictateHelper, Set<string>>();

export function prefersPaste(helper: DictateHelper, app: string | null): boolean {
  return app !== null && pastePreferredApps.get(helper)?.has(app) === true;
}

export function rememberPastePreferred(helper: DictateHelper, app: string | null): void {
  if (app === null) return;
  let apps = pastePreferredApps.get(helper);
  if (!apps) {
    apps = new Set();
    pastePreferredApps.set(helper, apps);
  }
  apps.add(app);
}

function forgetPastePreferred(helper: DictateHelper, app: string | null): void {
  if (app === null) return;
  pastePreferredApps.get(helper)?.delete(app);
}

function cancelPendingRestore(clipboard: ClipboardPort): void {
  const pending = pendingRestores.get(clipboard);
  if (!pending) return;
  clearTimeout(pending.timer);
  pendingRestores.delete(clipboard);
}

async function captureClipboardForPaste(
  clipboard: ClipboardPort,
  active: () => boolean,
): Promise<{ ok: true; saved: unknown } | { ok: false } | null> {
  try {
    const pending = pendingRestores.get(clipboard);
    const reused =
      pending !== undefined &&
      (await clipboard.readText().catch(() => undefined)) === pending.text &&
      pendingRestores.get(clipboard) === pending;
    if (!active()) return null;
    if (reused) {
      clearTimeout(pending.timer);
      pendingRestores.delete(clipboard);
      return { ok: true, saved: pending.saved };
    }
    return { ok: true, saved: await clipboard.snapshot() };
  } catch {
    return { ok: false };
  }
}

/**
 * Types through Accessibility, else pastes and gives the user their clipboard back; leaves the
 * text on the clipboard when the front app changed since `appAtStart` or Atlas may not type. A null
 * target permits copying only; errors settle as a clipboard result or a null outcome, and a null
 * return cancels delivery once `active()` turns false.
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
      cancelPendingRestore(clipboard);
      await clipboard.writeText(text);
      return { outcome: "left_on_clipboard", notice };
    } catch {
      return { outcome: null, notice: "Couldn't insert or copy. Your words are kept here." };
    }
  };
  try {
    if (!active()) return null;
    if (target === null) return leaveOnClipboard(NOTICES.copied);

    const fastPaste = target === undefined && prefersPaste(helper, appAtStart);
    let keep = false;
    let saved: unknown;
    const restoreLater = () => {
      const entry: PendingRestore = {
        saved,
        text,
        timer: setTimeout(() => {
          if (pendingRestores.get(clipboard) === entry) pendingRestores.delete(clipboard);
          // The user may have copied something new meanwhile; only undo our own write.
          void clipboard
            .readText()
            .then((now) => (now === text ? clipboard.restore(saved) : undefined))
            .catch(() => undefined);
        }, pasteSettleMs(appAtStart)),
      };
      pendingRestores.set(clipboard, entry);
    };

    if (fastPaste) {
      const [front, captured] = await Promise.all([
        helper.frontmost(),
        captureClipboardForPaste(clipboard, active),
      ]);
      if (!active()) return null;
      if (front.app !== appAtStart) return leaveOnClipboard(NOTICES.copied);
      if (captured === null) return null;
      if (!captured.ok) return leaveOnClipboard(NOTICES.copied);
      saved = captured.saved;
    } else {
      if ((await helper.frontmost()).app !== appAtStart) return leaveOnClipboard(NOTICES.copied);
      if (!active()) return null;
      const inserted = await helper.insertText({ text, ...(target !== undefined && { target }) });
      if (!active()) return null;
      if (inserted === "typed") return { outcome: "typed" };
      if (inserted === "accessibility_denied") return leaveOnClipboard(NOTICES.noAccessibility);
      if (inserted === "elevated_window") return leaveOnClipboard(NOTICES.elevated);
      if (inserted === "target_changed") return leaveOnClipboard(NOTICES.copied);

      // Accessibility sees no focused field in many Electron apps that do have one: paste anyway,
      // and keep the text on the clipboard in case there really was none.
      keep = inserted === "no_focused_field";
      if (keep) {
        cancelPendingRestore(clipboard);
      } else {
        const captured = await captureClipboardForPaste(clipboard, active);
        if (captured === null) return null;
        if (!captured.ok) return leaveOnClipboard(NOTICES.copied);
        saved = captured.saved;
      }
    }

    if (!active()) return null;
    await clipboard.writeText(text);
    if (!active()) {
      if (!keep) await clipboard.restore(saved);
      return null;
    }
    const pasted = await helper.paste(target);
    // Esc after the paste went out still owes the user their own clipboard.
    if (!active()) {
      if (!keep) restoreLater();
      return null;
    }
    if (pasted === "accessibility_denied") return leaveOnClipboard(NOTICES.noAccessibility);
    if (pasted === "elevated_window") return leaveOnClipboard(NOTICES.elevated);
    if (pasted !== "pasted") {
      if (fastPaste) forgetPastePreferred(helper, appAtStart);
      return leaveOnClipboard(NOTICES.copied);
    }
    if (keep) return { outcome: "pasted" };
    if (target === undefined) rememberPastePreferred(helper, appAtStart);
    restoreLater();
    return { outcome: "pasted" };
  } catch {
    return leaveOnClipboard(NOTICES.copied);
  }
}

/** What the capsule says once text went where the user was: the check alone when typed or pasted,
 * `Copied. Press ⌘V.` beside it when left on the clipboard, else why it couldn't be typed. */
export function deliveredView(
  delivery: { outcome: string; notice?: string },
  paste: PasteKey,
): CapsuleView {
  if (!delivery.notice) return { kind: "done", words: null };
  if (delivery.notice === copiedWords(paste)) return { kind: "done", words: delivery.notice };
  if (delivery.notice === NO_ACCESSIBILITY)
    return {
      kind: "notice",
      text: delivery.notice,
      act: { label: "Allow typing", does: "typing-settings" },
    };
  return { kind: "notice", text: delivery.notice };
}
