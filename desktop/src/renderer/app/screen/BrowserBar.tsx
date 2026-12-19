// The browser bar over Atlas's browser's page in the pane: tabs, nav, address, find and zoom.
import { type FormEvent, useId, useRef, useState } from "react";
import { Icon, type IconName } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { MAX_URL } from "./page-frames";
import type { MediaOp, NavAction, ShownMedia, TabItem, TabOp } from "./screen-view";

const MOVES: [Exclude<NavAction, "go">, string, IconName][] = [
  ["back", "Back", "left"],
  ["forward", "Forward", "right"],
  ["reload", "Reload", "reload"],
];

const CANT_OPEN = "Atlas's browser can't open that address";
const ZOOM_STEPS = [0.5, 0.75, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2] as const;
const DEFAULT_ZOOM = 3;

/** An address Atlas's browser refused to open, as it said so; each refusal is a new object. */
export interface GoRefusal {
  url: string;
}

/** Open browser tabs above the address toolbar. */
export function TabStrip({
  tabs,
  canUse,
  onTabAction,
}: {
  tabs: TabItem[];
  canUse: boolean;
  onTabAction: (action: TabOp, tabId?: string, url?: string) => void;
}) {
  if (tabs.length === 0) return null;
  const canClose = canUse && tabs.length > 1;
  return (
    <div
      role="tablist"
      aria-label="Tabs"
      className="flex flex-none items-center gap-1 overflow-x-auto border-b border-hair bg-paper px-2.5 py-1.5"
    >
      {tabs.map((tab) => {
        const label = tabLabel(tab);
        return (
          <div
            key={tab.id}
            className={cn(
              "group flex max-w-44 min-w-0 items-center gap-1 rounded-[6px] px-2 py-1 text-faint transition-colors",
              tab.active
                ? "border border-hair bg-paper-2 font-medium text-ink"
                : "border border-transparent text-ink-3 hover:bg-paper-2 hover:text-ink",
            )}
          >
            <button
              type="button"
              role="tab"
              data-raw="chip"
              aria-selected={tab.active}
              title={tab.title || tab.url}
              disabled={!canUse}
              onClick={() => onTabAction("switch", tab.id)}
              className={cn(
                "min-w-0 flex-1 truncate text-left outline-none",
                canUse ? "cursor-pointer" : "cursor-default",
              )}
            >
              {label}
            </button>
            {canClose && (
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                aria-label={`Close ${label}`}
                title="Close tab"
                onClick={() => onTabAction("close", tab.id)}
              >
                <Icon name="x" size="xs" />
              </Button>
            )}
          </div>
        );
      })}
      <Button
        type="button"
        variant="ghost"
        size="icon-sm"
        aria-label="New tab"
        title={canUse ? "New tab" : "Press Take over to open a new tab"}
        disabled={!canUse}
        onClick={() => onTabAction("new")}
      >
        <Icon name="plus" size="xs" />
      </Button>
    </div>
  );
}

export function BrowserBar({
  url,
  held,
  canUse = held,
  canGoBack,
  canGoForward,
  refusal,
  onNav,
  onFind,
  onZoom,
  media,
  onMediaAction,
  onOpenWindow,
}: {
  url: string | null;
  held: boolean;
  canUse?: boolean;
  canGoBack: boolean;
  canGoForward: boolean;
  refusal: GoRefusal | null;
  onNav: (action: NavAction, url?: string) => void;
  onFind?: (query: string, forward?: boolean) => void;
  onZoom?: (level: number) => void;
  media?: ShownMedia | null;
  onMediaAction?: (action: MediaOp) => void;
  onOpenWindow?: (() => void) | undefined;
}) {
  const noteId = useId();
  const justFocused = useRef(false);
  const [typed, setTyped] = useState<string | null>(null);
  const [sent, setSent] = useState<{ address: string; typed: string } | null>(null);
  const [cant, setCant] = useState(false);
  const [shownUrl, setShownUrl] = useState(url);
  const [heardRefusal, setHeardRefusal] = useState(refusal);
  const [copiedUrl, setCopiedUrl] = useState<string | null>(null);
  const [finding, setFinding] = useState(false);
  const [findQuery, setFindQuery] = useState("");
  const [zoomIndex, setZoomIndex] = useState(DEFAULT_ZOOM);
  if (shownUrl !== url) {
    setShownUrl(url);
    setSent(null);
    setCant(false);
    setCopiedUrl(null);
  }
  if (heardRefusal !== refusal) {
    setHeardRefusal(refusal);
    if (refusal && sent?.address === refusal.url) {
      setTyped(sent.typed);
      setCant(true);
      setSent(null);
    }
  }
  if (!canUse && (typed !== null || cant)) {
    setTyped(null);
    setCant(false);
  }
  if (!held && finding) {
    setFinding(false);
    setFindQuery("");
  }
  const editing = canUse && typed !== null;
  const { host, path, secure } = addressParts(url ?? "");
  const copied = copiedUrl !== null && copiedUrl === url;
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const text = typed ?? "";
    const address = addressOf(text);
    if (!address) {
      setCant(true);
      return;
    }
    onNav("go", address);
    setSent({ address, typed: text });
    setTyped(null);
    setCant(false);
    event.currentTarget.querySelector("input")?.blur();
  };
  const stopEditing = () => {
    setTyped(null);
    setCant(false);
  };
  const copyAddress = () => {
    if (!url) return;
    const clip = window.atlas?.clipboard;
    if (clip) {
      clip.writeText(url);
    } else if (navigator.clipboard) {
      void navigator.clipboard.writeText(url).catch(() => undefined);
    }
    setCopiedUrl(url);
  };
  const stepZoom = (delta: number) => {
    if (!onZoom) return;
    const next = Math.max(0, Math.min(ZOOM_STEPS.length - 1, zoomIndex + delta));
    setZoomIndex(next);
    onZoom(ZOOM_STEPS[next] ?? 1);
  };
  const resetZoom = () => {
    if (!onZoom) return;
    setZoomIndex(DEFAULT_ZOOM);
    onZoom(1);
  };
  const closeFind = () => {
    setFinding(false);
    setFindQuery("");
    onFind?.("", true);
  };
  const moveDisabled: Record<Exclude<NavAction, "go">, boolean> = {
    back: !canUse || !canGoBack,
    forward: !canUse || !canGoForward,
    reload: !canUse,
  };
  const zoomPercent = Math.round((ZOOM_STEPS[zoomIndex] ?? 1) * 100);
  return (
    <div className="flex-none border-b border-hair bg-paper">
      <div role="toolbar" aria-label="Browser" className="flex items-center gap-0.5 px-2.5 py-1.5">
        {MOVES.map(([action, label, icon]) => (
          <Button
            key={action}
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label={label}
            title={label}
            disabled={moveDisabled[action]}
            onClick={() => onNav(action)}
          >
            <Icon name={icon} size="s" />
          </Button>
        ))}
        <form className="relative ml-1 min-w-0 flex-1" onSubmit={submit}>
          <input
            aria-label="Address"
            aria-invalid={cant || undefined}
            aria-describedby={cant ? noteId : undefined}
            value={editing ? typed : (url ?? "")}
            readOnly={!canUse}
            maxLength={MAX_URL}
            spellCheck={false}
            autoComplete="off"
            onChange={(event) => {
              setTyped(event.target.value);
              setCant(false);
            }}
            onFocus={(event) => {
              if (!canUse) return;
              justFocused.current = true;
              setTyped((now) => now ?? url ?? "");
              event.target.select();
            }}
            onMouseUp={(event) => {
              if (!justFocused.current) return;
              justFocused.current = false;
              event.preventDefault();
            }}
            onBlur={() => {
              justFocused.current = false;
              if (!cant) setTyped(null);
            }}
            onKeyDown={(event) => {
              if (event.key !== "Escape") return;
              stopEditing();
              event.currentTarget.blur();
            }}
            className={cn(
              "w-full rounded-full border border-hair bg-paper-2 py-1.5 pr-3 pl-8 text-meta text-ink outline-none focus-visible:ring-2 focus-visible:ring-grow-line",
              !editing && "text-transparent",
              !canUse && "cursor-default",
            )}
          />
          <Icon
            name="lock"
            size="xs"
            className={cn(
              "pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-ink-3",
              (!secure || editing) && "invisible",
            )}
          />
          {!editing && (
            <span
              aria-hidden="true"
              className="pointer-events-none absolute inset-y-0 right-3 left-8 flex items-center overflow-hidden text-meta whitespace-nowrap"
            >
              <span className="text-ink">{host}</span>
              <span className="truncate text-ink-3">{path}</span>
            </span>
          )}
        </form>
        {url && (
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label="Copy address"
            title={copied ? "Copied" : "Copy address"}
            onMouseLeave={() => setCopiedUrl(null)}
            onClick={copyAddress}
          >
            <Icon name={copied ? "check" : "copy"} size="xs" />
          </Button>
        )}
        {media?.hasMedia && (
          <div className="flex flex-none items-center gap-0.5">
            {held && onMediaAction && (
              <>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  aria-label={media.playing ? "Pause media" : "Play media"}
                  title={media.playing ? "Pause media" : "Play media"}
                  onClick={() => onMediaAction("toggle_play")}
                >
                  <Icon name={media.playing ? "pause" : "play"} size="xs" />
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  aria-label={media.muted ? "Unmute media" : "Mute media"}
                  title={media.muted ? "Unmute page media" : "Mute page media"}
                  onClick={() => onMediaAction("toggle_mute")}
                >
                  {media.muted ? "Unmute" : "Mute"}
                </Button>
              </>
            )}
            {media.playing && !media.muted && onOpenWindow && (
              <Button
                type="button"
                variant="quiet"
                size="sm"
                title="Open Chrome window to hear audio"
                onClick={onOpenWindow}
              >
                Sound in window
              </Button>
            )}
          </div>
        )}
        {held && onFind && (
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label="Find in page"
            aria-pressed={finding}
            title="Find in page"
            onClick={() => (finding ? closeFind() : setFinding(true))}
          >
            <Icon name="search" size="xs" />
          </Button>
        )}
        {held && onZoom && (
          <div className="flex flex-none items-center">
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              aria-label="Zoom out"
              title="Zoom out"
              disabled={zoomIndex <= 0}
              onClick={() => stepZoom(-1)}
            >
              <Icon name="minus" size="xs" />
            </Button>
            {zoomIndex !== DEFAULT_ZOOM && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                aria-label="Reset zoom"
                title="Reset zoom"
                onClick={resetZoom}
              >
                {zoomPercent}%
              </Button>
            )}
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              aria-label="Zoom in"
              title="Zoom in"
              disabled={zoomIndex >= ZOOM_STEPS.length - 1}
              onClick={() => stepZoom(1)}
            >
              <Icon name="plus" size="xs" />
            </Button>
          </div>
        )}
      </div>
      {held && finding && onFind && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            onFind(findQuery, true);
          }}
          className="flex items-center gap-1 border-t border-hair-2 bg-paper-2 px-3 py-1.5"
        >
          <input
            aria-label="Find in page"
            placeholder="Find in page"
            value={findQuery}
            autoFocus
            onChange={(event) => {
              const next = event.target.value;
              setFindQuery(next);
              onFind(next, true);
            }}
            onKeyDown={(event) => {
              if (event.key === "Escape") {
                event.preventDefault();
                closeFind();
              } else if (event.key === "Enter" && event.shiftKey) {
                event.preventDefault();
                onFind(findQuery, false);
              }
            }}
            className="min-w-0 flex-1 rounded bg-paper px-2 py-1 text-meta text-ink outline-none focus-visible:ring-2 focus-visible:ring-grow-line"
          />
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label="Previous match"
            title="Previous match"
            disabled={!findQuery}
            onClick={() => onFind(findQuery, false)}
          >
            <Icon name="up" size="xs" />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label="Next match"
            title="Next match"
            disabled={!findQuery}
            onClick={() => onFind(findQuery, true)}
          >
            <Icon name="down" size="xs" />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label="Close find"
            title="Close find"
            onClick={closeFind}
          >
            <Icon name="x" size="xs" />
          </Button>
        </form>
      )}
      {cant && (
        <p id={noteId} role="alert" className="m-0 px-4 pb-1.5 text-faint text-ink-3">
          {CANT_OPEN}
        </p>
      )}
    </div>
  );
}

function tabLabel(tab: TabItem): string {
  const title = tab.title.trim();
  if (title) return title;
  const { host } = addressParts(tab.url);
  return host || "New tab";
}

function addressParts(url: string): { host: string; path: string; secure: boolean } {
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return { host: url, path: "", secure: false };
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:")
    return { host: url, path: "", secure: false };
  const path = parsed.pathname === "/" ? "" : parsed.pathname;
  return {
    host: parsed.host,
    path: `${path}${parsed.search}${parsed.hash}`,
    secure: parsed.protocol === "https:",
  };
}

/** The web address the user means, or null for one Atlas's browser won't open: http or https,
 * with a host and no name or password, as the service's own check. */
function addressOf(typed: string): string | null {
  const text = typed.trim();
  if (!text || /\s/.test(text)) return null;
  const local = /^localhost(:\d+)?(\/|$)/i.test(text);
  const meant = text.includes("://")
    ? text
    : local
      ? `http://${text}`
      : text.includes(".")
        ? `https://${text}`
        : null;
  if (!meant) return null;
  try {
    const parsed = new URL(meant);
    const web = parsed.protocol === "http:" || parsed.protocol === "https:";
    return web && parsed.hostname && !parsed.username && !parsed.password ? meant : null;
  } catch {
    return null;
  }
}
