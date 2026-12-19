// Live local dev-server preview and Atlas Browser switcher for the Code workspace's Browser tab.
import { useStore } from "@nanostores/react";
import { type ReactNode, use, useState } from "react";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { type Screen, ScreenContext } from "../../store/screen";
import { SCREEN_ITEM, type SidePane, SidePaneContext } from "../../store/side-pane";
import { useBoxHandles } from "./box-handle";

const QUICK_LAUNCH_HOSTS = ["localhost:3000", "localhost:5173"] as const;
const LOCALHOST_URL_RE = /https?:\/\/(?:localhost|127\.0\.0\.1):\d+(?:\/[^\s"'<>]*)?/gi;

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

function hostOf(url: string | null): string {
  if (!url) return "No server connected";
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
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
  const box = useBoxHandles();
  const screen = use(ScreenContext);
  const sidePane = use(SidePaneContext);
  const loadedUrl = normalizePreviewUrl(activeUrl ?? detectedUrl ?? "");
  const [draft, setDraft] = useState(loadedUrl ?? "");
  const [syncedUrl, setSyncedUrl] = useState(loadedUrl);
  const [reloadCount, setReloadCount] = useState(0);

  if (syncedUrl !== loadedUrl) {
    setSyncedUrl(loadedUrl);
    setDraft(loadedUrl ?? "");
  }

  const navigate = (raw: string) => {
    const next = normalizePreviewUrl(raw);
    if (!next) {
      toast("Enter a valid http or https URL.");
      return;
    }
    setDraft(next);
    if (next === loadedUrl) setReloadCount((count) => count + 1);
    onNavigate(next);
  };

  const sendUrl = () => {
    if (!loadedUrl) return;
    const text = `Inspect the preview at ${loadedUrl}`;
    if (box?.put(text, "Browser preview")) box.focus();
    else {
      void navigator.clipboard?.writeText(text);
      toast("Copied the preview URL. Paste it into your message.");
    }
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-none items-center gap-1.5 border-b border-hair bg-paper-2 px-2.5 py-1.5">
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          aria-label="Reload preview"
          disabled={!loadedUrl}
          onClick={() => setReloadCount((count) => count + 1)}
        >
          <Icon name="reload" size="xs" />
        </Button>
        <form
          className="min-w-0 flex-1"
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
            className="h-[26px] w-full rounded-md bg-paper px-2 font-mono text-faint text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)] outline-none placeholder:text-ink-3 focus-visible:shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
          />
        </form>
        <Button type="button" variant="faint" size="sm" disabled={!loadedUrl} onClick={sendUrl}>
          Send URL
        </Button>
        {screen && sidePane && (
          <AtlasBrowserButton screen={screen} sidePane={sidePane} sessionId={sessionId} />
        )}
      </div>
      <div className="relative min-h-0 flex-1 bg-paper">
        {loadedUrl ? (
          <iframe
            key={`${loadedUrl}:${reloadCount}`}
            src={loadedUrl}
            title="Browser preview"
            sandbox="allow-scripts allow-forms allow-popups"
            className="h-full w-full border-0 bg-paper"
          />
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
      <div className="flex h-7 flex-none items-center justify-between border-t border-hair bg-paper-2 px-3 font-mono text-faint text-ink-3">
        <span className="min-w-0 truncate">{hostOf(loadedUrl)}</span>
        <span className="flex-none">{loadedUrl ? "Local preview" : "Ready"}</span>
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
