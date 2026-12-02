// window.atlas.clipboard: the Screen's paste and a Copy click's text, bounded by main. Main answers
// in main/clipboard-text.ts (`answerClipboard`).
import { custom, edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** Clipboard access stays inside the desktop or website bridge. */
    clipboard?: {
      /** Desktop clipboard text for the Screen's ⌘V; "" unless the main window is focused.
       * The website uses the browser's own paste and refuses programmatic reads here. */
      readText(): Promise<string>;
      /** A Copy click's text; false if this window cannot write or the text exceeds the bound. */
      writeText(text: string): Promise<boolean>;
    };
  }
}

const writeText = invoke<(text: string) => Promise<boolean>>("atlas:clipboard-write-text", 1);

export const clipboardEdge = edge(
  "clipboard",
  {
    readText: invoke("atlas:clipboard-text"),
    writeText: custom(
      (pipe) => (text: string) =>
        pipe.invoke(writeText, text).then((answer: unknown) => answer === true),
    ),
  },
  { writeText },
);
