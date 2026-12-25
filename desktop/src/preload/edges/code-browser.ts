// window.atlas.codeBrowser: embedded Chromium browser preview for Atlas Code's Browser tab.
// Main answers in main/code-browser/index.ts.
import { edge, event, invoke, send } from "../edge";

export interface CodeBrowserBounds {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface CodeBrowserAttachParams {
  sessionId: string;
  url?: string | null;
  bounds?: CodeBrowserBounds;
}

export type CodeBrowserAttachResult =
  { ok: true; viewId: string; url: string | null } | { ok: false; error: string };

export type CodeBrowserActionResult = { ok: true } | { ok: false; error: string };

export type CodeBrowserScreenshotResult =
  | {
      ok: true;
      dataBase64: string;
      mimeType: "image/png";
      width: number;
      height: number;
      url: string | null;
    }
  | { ok: false; error: string };

export type CodeBrowserEvent =
  | { kind: "navigated"; viewId: string; url: string; title: string }
  | { kind: "loading"; viewId: string; loading: boolean }
  | {
      kind: "console-error";
      viewId: string;
      level: "error" | "warning";
      message: string;
      source: string;
      line: number;
      timestamp: number;
    }
  | {
      kind: "network-error";
      viewId: string;
      method: string;
      url: string;
      statusCode: number | null;
      errorText: string;
      timestamp: number;
    }
  | {
      kind: "load-error";
      viewId: string;
      url: string;
      errorCode: number;
      errorDescription: string;
      timestamp: number;
    }
  | {
      kind: "crashed";
      viewId: string;
      reason: string;
      timestamp: number;
    }
  | { kind: "devtools"; viewId: string; open: boolean };

export interface CodeBrowserBridge {
  attach(params: CodeBrowserAttachParams): Promise<CodeBrowserAttachResult>;
  navigate(viewId: string, url: string): Promise<CodeBrowserActionResult>;
  reload(viewId: string): void;
  setBounds(viewId: string, bounds: CodeBrowserBounds): void;
  hide(viewId: string): void;
  destroy(viewId: string): Promise<void>;
  openDevTools(viewId: string): Promise<CodeBrowserActionResult>;
  captureScreenshot(viewId: string): Promise<CodeBrowserScreenshotResult>;
  onEvent(listener: (event: CodeBrowserEvent) => void): () => void;
}

declare module "../bridge" {
  interface AtlasBridge {
    /** Embedded Chromium browser preview for Atlas Code; absent in web builds. */
    codeBrowser?: CodeBrowserBridge;
  }
}

export const codeBrowserEdge = edge("codeBrowser", {
  attach: invoke("atlas:code-browser-attach", 1),
  navigate: invoke("atlas:code-browser-navigate", 2),
  reload: send("atlas:code-browser-reload", 1),
  setBounds: send("atlas:code-browser-bounds", 2),
  hide: send("atlas:code-browser-hide", 1),
  destroy: invoke("atlas:code-browser-destroy", 1),
  openDevTools: invoke("atlas:code-browser-devtools", 1),
  captureScreenshot: invoke("atlas:code-browser-screenshot", 1),
  onEvent: event("atlas:code-browser-event"),
});
