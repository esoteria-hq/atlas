// Embedded Chromium preview (WebContentsView) with iframe fallback for Atlas Code's Browser tab.
import { useStore } from "@nanostores/react";
import { type ReactNode, use, useState } from "react";
import type {
  CodeBrowserBounds,
  CodeBrowserBridge,
  CodeBrowserEvent,
} from "../../../preload/edges/code-browser";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { FIELD_LOOK } from "../../components/ui/field";
import { type Screen, ScreenContext } from "../../store/screen";
import { SCREEN_ITEM, type SidePane, SidePaneContext } from "../../store/side-pane";
import { useBoxHandles } from "./box-handle";

const QUICK_LAUNCH_HOSTS = ["localhost:3000", "localhost:5173"] as const;
const LOCALHOST_URL_RE = /https?:\/\/(?:localhost|127\.0\.0\.1):\d+(?:\/[^\s"'<>]*)?/gi;
const MAX_CAPTURED_ERRORS = 100;

interface CapturedPreviewError {
  readonly id: number;
  readonly kind: "console" | "network" | "load" | "crash";
  readonly summary: string;
  readonly detail: string;
  readonly timestamp: number;
}

/** Returns the last localhost or 127.0.0.1 URL mentioned in command output, if any. */
export function extractLocalhostUrl(text: string): string | null {
  let found: string | null = null;
  for (const match of text.matchAll(LOCALHOST_URL_RE)) {
    found = match[0].replace(/[.,;!?)]+$/, "");
  }
  return found;
}

/** Normalizes user input (e.g. `localhost:3000`) into a safe http(s) preview URL. */
function normalizePreviewUrl(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  let candidate: string;
  if (/^https?:\/\//i.test(trimmed)) {
    candidate = trimmed;
  } else if (/^(?:localhost|127\.0\.0\.1)(?::\d+)?(?:\/|$)/i.test(trimmed)) {
    candidate = `http://${trimmed}`;
  } else if (/^[a-z][a-z0-9+.-]*:/i.test(trimmed)) {
    return null;
  } else {
    candidate = `http://${trimmed}`;
  }
  try {
    const parsed = new URL(candidate);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    const pathname = parsed.pathname === "/" && !trimmed.endsWith("/") ? "" : parsed.pathname;
    return `${parsed.origin}${pathname}${parsed.search}${parsed.hash}`;
  } catch {
    return null;
  }
}

function isLocalhostUrl(url: string): boolean {
  try {
    const host = new URL(url).hostname.toLowerCase();
    return host === "localhost" || host === "127.0.0.1" || host === "[::1]";
  } catch {
    return false;
  }
}

function hostOf(url: string | null): string {
  if (!url) return "No server connected";
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
}

function codeBrowserBridge(): CodeBrowserBridge | null {
  return typeof window !== "undefined" ? (window.atlas?.codeBrowser ?? null) : null;
}

function readSlotBounds(slot: HTMLElement | null): CodeBrowserBounds | null {
  if (!slot) return null;
  const rect = slot.getBoundingClientRect();
  return {
    x: Math.round(rect.left),
    y: Math.round(rect.top),
    width: Math.max(0, Math.round(rect.width)),
    height: Math.max(0, Math.round(rect.height)),
  };
}

function sameBounds(a: CodeBrowserBounds | null, b: CodeBrowserBounds | null): boolean {
  if (!a || !b) return false;
  return a.x === b.x && a.y === b.y && a.width === b.width && a.height === b.height;
}

function formatErrorEvent(event: CodeBrowserEvent, id: number): CapturedPreviewError | null {
  switch (event.kind) {
    case "console-error": {
      const place = event.source
        ? `${shortSource(event.source)}${event.line > 0 ? `:${event.line}` : ""}`
        : "";
      return {
        id,
        kind: "console",
        summary: event.message,
        detail: place ? `Console error at ${place}` : "Console error",
        timestamp: event.timestamp,
      };
    }
    case "network-error": {
      const status = event.statusCode !== null ? `${event.statusCode}` : event.errorText;
      return {
        id,
        kind: "network",
        summary: `${event.method} ${event.url} (${status})`,
        detail: event.errorText,
        timestamp: event.timestamp,
      };
    }
    case "load-error":
      return {
        id,
        kind: "load",
        summary: `${event.errorDescription} (${event.errorCode})`,
        detail: event.url || "Page failed to load",
        timestamp: event.timestamp,
      };
    case "crashed":
      return {
        id,
        kind: "crash",
        summary: `Preview renderer stopped (${event.reason})`,
        detail: "Reload preview to recover.",
        timestamp: event.timestamp,
      };
    case "navigated":
    case "loading":
    case "devtools":
      return null;
  }
}

function shortSource(source: string): string {
  try {
    const parsed = new URL(source);
    return `${parsed.pathname}${parsed.search}`;
  } catch {
    return source;
  }
}

function formatErrorsForAgent(url: string | null, errors: readonly CapturedPreviewError[]): string {
  const header = url
    ? `Fix these browser preview errors on ${url}:`
    : "Fix these browser preview errors:";
  const lines = errors
    .slice(-20)
    .map((item) => `- [${item.kind}] ${item.summary} (${item.detail})`);
  return `${header}\n${lines.join("\n")}`;
}

function pngFileFromBase64(dataBase64: string, url: string | null): File {
  const binary = atob(dataBase64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  const slug = (hostOf(url).replace(/[^a-z0-9.-]+/gi, "-") || "preview").slice(0, 40);
  return new File([bytes], `browser-preview-${slug}.png`, { type: "image/png" });
}

interface BrowserPreviewController {
  attach(slot: HTMLDivElement | null): (() => void) | undefined;
  sync(url: string | null): void;
  reload(): void;
  openDevTools(): void;
  captureScreenshot(
    onResult: (result: Awaited<ReturnType<CodeBrowserBridge["captureScreenshot"]>> | null) => void,
  ): void;
}

function createBrowserPreviewController({
  bridge,
  sessionId,
  onReady,
  onNavigated,
  onLoading,
  onDevTools,
  onError,
}: {
  bridge: CodeBrowserBridge;
  sessionId: string;
  onReady: (ready: boolean) => void;
  onNavigated: (url: string) => void;
  onLoading: (loading: boolean) => void;
  onDevTools: (open: boolean) => void;
  onError: (captured: CapturedPreviewError) => void;
}): BrowserPreviewController {
  let slotEl: HTMLDivElement | null = null;
  let viewId: string | null = null;
  let attaching = false;
  let disposed = false;
  let targetUrl: string | null = null;
  let lastNavigatedUrl: string | null = null;
  let lastBounds: CodeBrowserBounds | null = null;
  let nextErrorId = 1;
  let pendingEvents: CodeBrowserEvent[] = [];

  const handleEvent = (event: CodeBrowserEvent) => {
    if (event.kind === "navigated") {
      onNavigated(event.url);
      return;
    }
    if (event.kind === "loading") {
      onLoading(event.loading);
      return;
    }
    if (event.kind === "devtools") {
      onDevTools(event.open);
      return;
    }
    const captured = formatErrorEvent(event, nextErrorId);
    if (captured) {
      nextErrorId += 1;
      onError(captured);
    }
  };

  const syncBounds = (force = false) => {
    if (disposed || !viewId || !slotEl || !targetUrl) return;
    const bounds = readSlotBounds(slotEl);
    if (!bounds) return;
    if (!force && sameBounds(lastBounds, bounds)) return;
    lastBounds = bounds;
    bridge.setBounds(viewId, bounds);
  };

  const ensureAttached = () => {
    if (disposed || !slotEl || viewId || attaching || !targetUrl) return;
    attaching = true;
    const initialUrl = targetUrl;
    const initialBounds = readSlotBounds(slotEl);
    void bridge
      .attach({
        sessionId,
        url: initialUrl,
        ...(initialBounds ? { bounds: initialBounds } : {}),
      })
      .then((result) => {
        attaching = false;
        const queued = pendingEvents;
        pendingEvents = [];
        if (!result.ok) {
          if (!disposed) toast(result.error);
          return;
        }
        if (disposed) {
          void bridge.destroy(result.viewId);
          return;
        }
        viewId = result.viewId;
        lastNavigatedUrl = initialUrl;
        lastBounds = initialBounds;
        for (const event of queued) {
          if (event.viewId === viewId) handleEvent(event);
        }
        onReady(true);
        if (!targetUrl) {
          lastNavigatedUrl = null;
          lastBounds = null;
          bridge.hide(result.viewId);
        } else {
          if (targetUrl !== initialUrl) {
            lastNavigatedUrl = targetUrl;
            void bridge.navigate(result.viewId, targetUrl);
          }
          syncBounds(false);
        }
      });
  };

  const attach = (slot: HTMLDivElement | null): (() => void) | undefined => {
    if (!slot) return undefined;
    disposed = false;
    slotEl = slot;
    const offEvent = bridge.onEvent((event) => {
      if (disposed) return;
      if (!viewId) {
        if (attaching && pendingEvents.length < 200) pendingEvents.push(event);
        return;
      }
      if (event.viewId !== viewId) return;
      handleEvent(event);
    });

    const onResize = () => syncBounds(false);
    const observer = typeof ResizeObserver !== "undefined" ? new ResizeObserver(onResize) : null;
    observer?.observe(slot);
    window.addEventListener("resize", onResize);

    if (targetUrl) ensureAttached();

    return () => {
      disposed = true;
      slotEl = null;
      lastBounds = null;
      lastNavigatedUrl = null;
      pendingEvents = [];
      observer?.disconnect();
      window.removeEventListener("resize", onResize);
      offEvent();
      const activeViewId = viewId;
      viewId = null;
      attaching = false;
      if (activeViewId) void bridge.destroy(activeViewId);
    };
  };

  const sync = (nextUrl: string | null) => {
    targetUrl = nextUrl;
    if (disposed || !slotEl) return;
    if (!nextUrl) {
      lastNavigatedUrl = null;
      lastBounds = null;
      if (viewId) bridge.hide(viewId);
      return;
    }
    if (!viewId) {
      ensureAttached();
      return;
    }
    if (lastNavigatedUrl !== nextUrl) {
      lastNavigatedUrl = nextUrl;
      void bridge.navigate(viewId, nextUrl);
    }
    syncBounds(false);
  };

  const reload = () => {
    if (viewId) bridge.reload(viewId);
  };

  const openDevTools = () => {
    if (!viewId) return;
    void bridge.openDevTools(viewId).then((result) => {
      if (!disposed && !result.ok) toast(result.error);
    });
  };

  const captureScreenshot: BrowserPreviewController["captureScreenshot"] = (onResult) => {
    if (!viewId) {
      onResult(null);
      return;
    }
    void bridge.captureScreenshot(viewId).then((result) => {
      onResult(disposed ? null : result);
    });
  };

  return { attach, sync, reload, openDevTools, captureScreenshot };
}

export function CodeBrowserTab({
  sessionId,
  detectedUrl,
  activeUrl,
  onNavigate,
}: {
  sessionId: string;
  detectedUrl: string | null;
  activeUrl: string | null;
  onNavigate: (url: string) => void;
}): ReactNode {
  return (
    <CodeBrowserSession
      key={sessionId}
      sessionId={sessionId}
      detectedUrl={detectedUrl}
      activeUrl={activeUrl}
      onNavigate={onNavigate}
    />
  );
}

function CodeBrowserSession({
  sessionId,
  detectedUrl,
  activeUrl,
  onNavigate,
}: {
  sessionId: string;
  detectedUrl: string | null;
  activeUrl: string | null;
  onNavigate: (url: string) => void;
}): ReactNode {
  const bridge = codeBrowserBridge();
  const box = useBoxHandles();
  const screen = use(ScreenContext);
  const sidePane = use(SidePaneContext);
  const loadedUrl = normalizePreviewUrl(activeUrl ?? detectedUrl ?? "");

  const [draft, setDraft] = useState(loadedUrl ?? "");
  const [syncedUrl, setSyncedUrl] = useState(loadedUrl);
  const [navigatedUrl, setNavigatedUrl] = useState<string | null>(null);
  const [reloadCount, setReloadCount] = useState(0);
  const [viewReady, setViewReady] = useState(false);
  const [loading, setLoading] = useState(false);
  const [devToolsOpen, setDevToolsOpen] = useState(false);
  const [errors, setErrors] = useState<CapturedPreviewError[]>([]);
  const [errorsOpen, setErrorsOpen] = useState(false);
  const [capturing, setCapturing] = useState(false);

  if (syncedUrl !== loadedUrl) {
    setSyncedUrl(loadedUrl);
    setNavigatedUrl(null);
    setDraft(loadedUrl ?? "");
  }

  const [controller] = useState<BrowserPreviewController | null>(() =>
    bridge
      ? createBrowserPreviewController({
          bridge,
          sessionId,
          onReady: setViewReady,
          onNavigated: (url) => {
            setNavigatedUrl(url);
            setDraft(url);
          },
          onLoading: setLoading,
          onDevTools: setDevToolsOpen,
          onError: (captured) => {
            setErrors((prev) => [...prev.slice(-(MAX_CAPTURED_ERRORS - 1)), captured]);
          },
        })
      : null,
  );

  const currentUrl = navigatedUrl ?? loadedUrl;

  const sendToComposer = (text: string, fallbackNotice: string) => {
    if (box?.put(text, "Browser preview")) box.focus();
    else {
      void navigator.clipboard?.writeText(text);
      toast(fallbackNotice);
    }
  };

  const navigate = (raw: string) => {
    const next = normalizePreviewUrl(raw);
    if (!next) {
      toast("Enter a valid http or https URL.");
      return;
    }
    setDraft(next);
    setNavigatedUrl(null);
    if (next === loadedUrl) {
      if (controller && viewReady) controller.reload();
      else setReloadCount((count) => count + 1);
    }
    onNavigate(next);
  };

  const handleReload = () => {
    if (!loadedUrl) return;
    if (controller && viewReady) {
      setErrors([]);
      controller.reload();
    } else {
      setReloadCount((count) => count + 1);
    }
  };

  const handleSendErrors = () => {
    if (errors.length === 0) return;
    sendToComposer(
      formatErrorsForAgent(currentUrl, errors),
      "Copied preview errors. Paste them into your message.",
    );
  };

  const handleScreenshot = () => {
    if (!controller || !viewReady || !loadedUrl || capturing) return;
    setCapturing(true);
    controller.captureScreenshot((result) => {
      setCapturing(false);
      if (!result) return;
      if (!result.ok) {
        toast(result.error);
        return;
      }
      const targetUrl = result.url ?? currentUrl;
      const file = pngFileFromBase64(result.dataBase64, targetUrl);
      const prompt = targetUrl
        ? `Inspect this browser preview screenshot (${targetUrl}).`
        : "Inspect this browser preview screenshot.";
      if (box?.stageMarkup(file, prompt)) {
        toast("Attached preview screenshot to the message.");
      } else {
        sendToComposer(prompt, "Copied screenshot prompt. Paste it into your message.");
      }
    });
  };

  const sendUrl = () => {
    if (!currentUrl) return;
    sendToComposer(
      `Inspect the preview at ${currentUrl}`,
      "Copied the preview URL. Paste it into your message.",
    );
  };

  const iframeSandbox =
    loadedUrl && isLocalhostUrl(loadedUrl)
      ? "allow-scripts allow-forms allow-popups allow-same-origin"
      : "allow-scripts allow-forms allow-popups";

  const errorLabel = errors.length > 0 ? `Errors · ${errors.length}` : "Errors";

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-none flex-wrap items-center gap-1.5 border-b border-hair bg-paper-2 px-2.5 py-1.5">
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          aria-label="Reload preview"
          disabled={!loadedUrl}
          onClick={handleReload}
        >
          <Icon name="reload" size="xs" />
        </Button>
        <form
          className="min-w-[140px] flex-1"
          onSubmit={(event) => {
            event.preventDefault();
            navigate(draft);
          }}
        >
          <input
            data-raw="field"
            type="text"
            aria-label="Preview URL"
            placeholder="http://localhost:3000"
            value={draft}
            autoComplete="off"
            spellCheck={false}
            onChange={(event) => setDraft(event.target.value)}
            className={`${FIELD_LOOK} h-[26px] w-full px-2 font-mono text-faint`}
          />
        </form>
        {bridge ? (
          <div className="flex flex-none items-center gap-1">
            <Button
              type="button"
              variant="faint"
              size="sm"
              aria-pressed={devToolsOpen}
              disabled={!loadedUrl || !viewReady}
              onClick={() => controller?.openDevTools()}
            >
              DevTools
            </Button>
            <Button
              type="button"
              variant="faint"
              size="sm"
              aria-pressed={errorsOpen}
              disabled={!loadedUrl && errors.length === 0}
              onClick={() => setErrorsOpen((open) => !open)}
            >
              {errorLabel}
            </Button>
            <Button
              type="button"
              variant="faint"
              size="sm"
              disabled={errors.length === 0}
              onClick={handleSendErrors}
            >
              Send errors
            </Button>
            <Button
              type="button"
              variant="faint"
              size="sm"
              disabled={!loadedUrl || !viewReady || capturing}
              onClick={handleScreenshot}
            >
              Screenshot
            </Button>
          </div>
        ) : (
          <Button type="button" variant="faint" size="sm" disabled={!currentUrl} onClick={sendUrl}>
            Send URL
          </Button>
        )}
        {screen && sidePane && (
          <AtlasBrowserButton screen={screen} sidePane={sidePane} sessionId={sessionId} />
        )}
      </div>

      <div
        ref={controller ? controller.attach : undefined}
        data-testid="code-browser-slot"
        className="relative min-h-0 flex-1 bg-paper"
      >
        {controller && (
          <span
            aria-hidden="true"
            className="hidden"
            ref={(node) => {
              if (node) controller.sync(loadedUrl);
            }}
          />
        )}
        {loadedUrl ? (
          bridge ? (
            <div className="flex h-full w-full items-center justify-center text-meta text-ink-3">
              {loading ? "Loading preview..." : ""}
            </div>
          ) : (
            <iframe
              key={`${loadedUrl}:${reloadCount}`}
              src={loadedUrl}
              title="Browser preview"
              sandbox={iframeSandbox}
              className="h-full w-full border-0 bg-paper"
            />
          )
        ) : (
          <div className="flex h-full flex-col items-center justify-center gap-3 p-6 text-center">
            <Icon name="browser" size="l" className="text-ink-3" />
            <p className="m-0 max-w-xs text-meta text-ink-3">
              Preview a local dev server here, or start one in Terminal.
            </p>
            <div className="flex flex-wrap items-center justify-center gap-1.5">
              {QUICK_LAUNCH_HOSTS.map((host) => (
                <button
                  key={host}
                  data-raw="chip"
                  type="button"
                  onClick={() => navigate(host)}
                  className="h-[26px] rounded-full bg-paper-2 px-2.5 font-mono text-faint text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)] hover:bg-paper-3 hover:text-ink"
                >
                  {host}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      {bridge && errorsOpen && (
        <section
          aria-label="Preview errors"
          className="flex max-h-48 flex-none flex-col border-t border-hair bg-paper-2"
        >
          <div className="flex flex-none items-center justify-between border-b border-hair-2 px-3 py-1.5">
            <span className="text-faint font-medium text-ink">{errorLabel}</span>
            <div className="flex items-center gap-1">
              <Button
                type="button"
                variant="faint"
                size="sm"
                disabled={errors.length === 0}
                onClick={() => setErrors([])}
              >
                Clear
              </Button>
              <Button
                type="button"
                variant="quiet"
                size="sm"
                disabled={errors.length === 0}
                onClick={handleSendErrors}
              >
                Send errors to agent
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="icon-xs"
                aria-label="Close errors"
                onClick={() => setErrorsOpen(false)}
              >
                <Icon name="x" size="xs" />
              </Button>
            </div>
          </div>
          {errors.length === 0 ? (
            <p className="m-0 px-3 py-3 text-faint text-ink-3">
              No console or network errors captured yet.
            </p>
          ) : (
            <ul className="m-0 list-none divide-y divide-hair-2 overflow-y-auto p-0">
              {errors.map((item) => (
                <li key={item.id} className="px-3 py-1.5">
                  <div className="flex items-baseline justify-between gap-2">
                    <span className="font-mono text-faint text-ink break-all">{item.summary}</span>
                    <span className="flex-none font-mono text-faint text-ink-3">{item.kind}</span>
                  </div>
                  {item.detail && (
                    <div className="truncate font-mono text-faint text-ink-3">{item.detail}</div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <div className="flex h-7 flex-none items-center justify-between border-t border-hair bg-paper-2 px-3 font-mono text-faint text-ink-3">
        <span className="min-w-0 truncate">{hostOf(currentUrl)}</span>
        <span className="flex-none">
          {!loadedUrl
            ? "Ready"
            : bridge
              ? loading
                ? "Loading"
                : "Embedded preview"
              : "Local preview"}
        </span>
      </div>
    </div>
  );
}

function AtlasBrowserButton({
  screen,
  sidePane,
  sessionId,
}: {
  screen: Screen;
  sidePane: SidePane;
  sessionId: string;
}) {
  const state = useStore(screen.$screen);
  const active =
    state.available && (state.sessionId === sessionId || state.paneSessionId === sessionId);
  if (!active) return null;
  return (
    <Button
      type="button"
      variant="quiet"
      size="sm"
      onClick={() => sidePane.open(sessionId, SCREEN_ITEM)}
    >
      Atlas browser
    </Button>
  );
}
