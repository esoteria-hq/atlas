// The Mac clipboard's text for `window.atlas.clipboard.readText`: the main window's alone, and only
// while it is in front, as the user presses ⌘V in Take over (renderer/app/screen/mac-keys.ts).
// The text may be a password, so it is never logged.
import type { Clipboard } from "electron";
import { CLIPBOARD_TEXT_LIMIT } from "../shared/clipboard";
import { clipboardEdge } from "../preload/edges/clipboard";
import { answer } from "./answer";

/** The clipboard's text when `sender` is the main window's and that window has focus, else "". */
export async function clipboardTextFor(
  sender: object,
  mainWindow: { webContents: object; isFocused(): boolean },
  readText: () => Promise<string>,
): Promise<string> {
  return sender === mainWindow.webContents && mainWindow.isFocused() ? readText() : "";
}

/** A Copy click's bounded text; another window or a background caller cannot replace clipboard. */
export async function writeClipboardTextFor(
  sender: object,
  mainWindow: { webContents: object; isFocused(): boolean },
  text: unknown,
  writeText: (text: string) => Promise<void>,
): Promise<boolean> {
  if (
    sender !== mainWindow.webContents ||
    !mainWindow.isFocused() ||
    typeof text !== "string" ||
    text.length > CLIPBOARD_TEXT_LIMIT
  )
    return false;
  await writeText(text);
  return true;
}

/** window.atlas.clipboard (preload/edges/clipboard.ts), for `mainWindow` alone. */
export function answerClipboard(
  mainWindow: Parameters<typeof clipboardTextFor>[1],
  clipboard: Pick<Clipboard, "readText" | "writeText">,
): void {
  answer(clipboardEdge, {
    readText: (event) => clipboardTextFor(event.sender, mainWindow, () => clipboard.readText()),
    writeText: (event, text: unknown) =>
      writeClipboardTextFor(event.sender, mainWindow, text, (value) => clipboard.writeText(value)),
  });
}
