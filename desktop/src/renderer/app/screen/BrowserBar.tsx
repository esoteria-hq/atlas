// The browser bar over Atlas's browser's page in the pane: back, forward, reload and the address.
import { type FormEvent, useId, useState } from "react";
import { Icon, type IconName } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { MAX_URL } from "./page-frames";
import type { NavAction } from "./screen-view";

const MOVES: [Exclude<NavAction, "go">, string, IconName][] = [
  ["back", "Back", "left"],
  ["forward", "Forward", "right"],
  ["reload", "Reload", "reload"],
];

const CANT_OPEN = "Atlas's browser can't open that address";

/** An address Atlas's browser refused to open, as it said so; each refusal is a new object. */
export interface GoRefusal {
  url: string;
}

export function BrowserBar({
  url,
  held,
  canGoBack,
  canGoForward,
  refusal,
  onNav,
}: {
  url: string | null;
  held: boolean;
  canGoBack: boolean;
  canGoForward: boolean;
  refusal: GoRefusal | null;
  onNav: (action: NavAction, url?: string) => void;
}) {
  const noteId = useId();
  const [typed, setTyped] = useState<string | null>(null);
  const [sent, setSent] = useState<{ address: string; typed: string } | null>(null);
  const [cant, setCant] = useState(false);
  const [shownUrl, setShownUrl] = useState(url);
  const [heardRefusal, setHeardRefusal] = useState(refusal);
  if (shownUrl !== url) {
    setShownUrl(url);
    setSent(null);
    setCant(false);
  }
  if (heardRefusal !== refusal) {
    setHeardRefusal(refusal);
    if (refusal && sent?.address === refusal.url) {
      setTyped(sent.typed);
      setCant(true);
      setSent(null);
    }
  }
  if (!held && (typed !== null || cant)) {
    setTyped(null);
    setCant(false);
  }
  const editing = held && typed !== null;
  const { host, path, secure } = addressParts(url ?? "");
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
  const moveDisabled: Record<Exclude<NavAction, "go">, boolean> = {
    back: !held || !canGoBack,
    forward: !held || !canGoForward,
    reload: !held,
  };
  return (
    <div className="flex-none border-b border-hair-2">
      <div
        role="toolbar"
        aria-label="Browser"
        className="flex items-center gap-0.5 px-2.5 pt-1 pb-2"
      >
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
            readOnly={!held}
            maxLength={MAX_URL}
            spellCheck={false}
            autoComplete="off"
            onChange={(event) => {
              setTyped(event.target.value);
              setCant(false);
            }}
            onFocus={(event) => {
              if (!held) return;
              setTyped((now) => now ?? url ?? "");
              event.target.select();
            }}
            onBlur={() => {
              if (!cant) setTyped(null);
            }}
            onKeyDown={(event) => {
              if (event.key !== "Escape") return;
              stopEditing();
              event.currentTarget.blur();
            }}
            className={cn(
              "w-full rounded-full bg-paper-3 py-1.5 pr-3 pl-8 text-meta text-ink outline-none focus-visible:ring-2 focus-visible:ring-grow-line",
              !editing && "text-transparent",
              !held && "cursor-default",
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
      </div>
      {cant && (
        <p id={noteId} role="alert" className="m-0 px-4 pb-1.5 text-faint text-ink-3">
          {CANT_OPEN}
        </p>
      )}
    </div>
  );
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
  const meant = text.includes("://")
    ? text
    : text.includes(".") || /^localhost(:\d+)?(\/|$)/i.test(text)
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
