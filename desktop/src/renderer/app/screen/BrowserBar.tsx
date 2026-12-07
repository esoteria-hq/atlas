// The browser bar over Atlas's browser's page in the pane: back, forward, reload and the address.
// They move the page only while the user holds it; while Atlas does, they show where it is.
import { type FormEvent, useState } from "react";
import { Icon, type IconName } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import type { NavAction } from "./screen-view";

const MOVES: [Exclude<NavAction, "go">, string, IconName][] = [
  ["back", "Back", "left"],
  ["forward", "Forward", "right"],
  ["reload", "Reload", "reload"],
];

export function BrowserBar({
  url,
  held,
  onNav,
}: {
  url: string | null;
  held: boolean;
  onNav: (action: NavAction, url?: string) => void;
}) {
  const [typed, setTyped] = useState<string | null>(null);
  const editing = held && typed !== null;
  const { host, path, secure } = addressParts(url ?? "");
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const address = addressOf(typed ?? "");
    if (!address) return;
    onNav("go", address);
    setTyped(null);
    event.currentTarget.querySelector("input")?.blur();
  };
  return (
    <div
      role="toolbar"
      aria-label="Browser"
      className="flex flex-none items-center gap-0.5 border-b border-hair-2 px-2.5 pt-1 pb-2"
    >
      {MOVES.map(([action, label, icon]) => (
        <Button
          key={action}
          type="button"
          variant="ghost"
          size="icon-sm"
          aria-label={label}
          title={label}
          disabled={!held}
          onClick={() => onNav(action)}
        >
          <Icon name={icon} size="s" />
        </Button>
      ))}
      <form className="relative ml-1 min-w-0 flex-1" onSubmit={submit}>
        <input
          aria-label="Address"
          value={editing ? typed : (url ?? "")}
          readOnly={!held}
          spellCheck={false}
          autoComplete="off"
          onChange={(event) => setTyped(event.target.value)}
          onFocus={(event) => {
            if (!held) return;
            setTyped(url ?? "");
            event.target.select();
          }}
          onBlur={() => setTyped(null)}
          onKeyDown={(event) => {
            if (event.key !== "Escape") return;
            setTyped(null);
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
            !secure && "invisible",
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

/** The web address the user typed, given https:// when they left it out; null for anything else. */
function addressOf(typed: string): string | null {
  const text = typed.trim();
  if (/^https?:\/\/\S+$/i.test(text)) return text;
  if (!text || /\s/.test(text) || /^[a-z][a-z0-9+.-]*:\/\//i.test(text)) return null;
  return text.includes(".") || /^localhost(:\d+)?(\/|$)/i.test(text) ? `https://${text}` : null;
}
