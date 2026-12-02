// What the Connectors page and its drawers share (old Atlas apps/desktop/src/renderer/views/atlas/
// ConnectorsMarks.tsx, ConnectorsSheet.tsx `Kv`, ConnectorsScreen.tsx's search lines; ESO-429's
// design): a connector's mark, its facts with their icons, an app's tile and the grid the tiles and
// connected cards share, what the search says, and the last sign-in that didn't connect.
import { Fragment, type ReactNode, useId, useState } from "react";
import type { Connector, SignInProblem } from "../../api/connectors";
import { Icon, type IconName } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { logoOf } from "./connector-logos";
import { cn } from "../../lib/utils";

/** What a key says while Atlas hasn't answered. */
export const OFFLINE = "Atlas hasn't answered yet. Connect when it's back.";

/** The grid of app tiles and connected cards: three a row, two under 900 px of pane, one under
 * 560, 12 px apart. */
export const CATALOG_GRID =
  "grid grid-cols-1 gap-3 @min-[560px]:grid-cols-2 @min-[900px]:grid-cols-3";

/** What a tile's Connect does: its accessible name, and whether it waits. */
export interface TileConnect {
  label: string;
  onClick: () => void;
  disabled?: boolean;
  title?: string;
}

/** One app to add: its mark, its name, its line (what it is for, or why it can't be connected
 * here) and Connect, always in sight. The whole tile connects too, and Return on it presses
 * Connect. An app this Atlas can't connect has no key and a name in the second ink. */
export function AppTile({
  name,
  mark,
  line,
  locked,
  connect,
}: {
  name: string;
  mark: ReactNode;
  line: string;
  locked: boolean;
  connect: TileConnect | null;
}) {
  const described = useId();
  const live = connect !== null && !connect.disabled;
  const press = () => {
    if (live) connect.onClick();
  };
  return (
    <article
      aria-label={name}
      aria-describedby={described}
      tabIndex={-1}
      data-roving=""
      data-app-tile=""
      // Return on the tile presses Connect: a key that acts, so the window's fresh-press guard
      // refuses a held Return's repeats here too.
      data-acts-on-return=""
      onKeyDown={(event) => {
        if (event.key !== "Enter" || event.target !== event.currentTarget) return;
        event.preventDefault();
        press();
      }}
      onClick={(event) => {
        // Connect's own press is the key's; a press anywhere else on the tile is the tile's.
        if (event.target instanceof Element && event.target.closest("button")) return;
        press();
      }}
      className={cn(
        "flex min-w-0 items-center gap-3 rounded-paper px-3.5 py-3 shadow-line transition-colors duration-150 ease-paper motion-reduce:transition-none",
        live && "cursor-pointer hover:bg-paper",
      )}
    >
      {mark}
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <b
          className={cn(
            "truncate text-body font-medium",
            locked ? "font-medium text-ink-2" : "text-ink",
          )}
        >
          {name}
        </b>
        <span id={described} title={line} className="line-clamp-2 text-faint text-ink-3">
          {line}
        </span>
      </span>
      {connect && (
        <Button
          size="sm"
          variant="quiet"
          className="flex-none"
          disabled={connect.disabled}
          title={connect.title}
          aria-label={connect.label}
          onClick={connect.onClick}
        >
          <Icon name="plus" size="xs" />
          Connect
        </Button>
      )}
    </article>
  );
}

/** Whether a connection reads, after a dot: ink while it does, the warning's red once it stopped
 * and needs the user (ESO-429: something Atlas tried, reading, that no longer goes). */
export function StatusWords({
  lost,
  className,
  children,
}: {
  lost: boolean;
  className?: string;
  children: ReactNode;
}) {
  return (
    <span
      className={cn(
        "inline-flex min-w-0 items-center gap-1.5",
        lost ? "text-warn" : "text-ink-3",
        className,
      )}
    >
      <span
        aria-hidden="true"
        className={cn("size-1.5 flex-none rounded-full", lost ? "bg-warn" : "bg-ink")}
      />
      <span className="truncate">{children}</span>
    </span>
  );
}

/** A group of a connector's panel: its heading, a few words beside it, a key of its own at the
 * right (a custom connector's Refresh tools), and what it holds. */
export function PanelGroup({
  label,
  aside,
  action,
  children,
}: {
  label: string;
  aside?: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  const heading = useId();
  return (
    <section aria-labelledby={heading} className="flex flex-col gap-2">
      <div className="flex flex-wrap items-baseline gap-x-2">
        <h3 id={heading} className="m-0 text-body font-medium">
          {label}
        </h3>
        {aside && <span className="text-faint text-ink-3">{aside}</span>}
        {action && <span className="ml-auto self-center">{action}</span>}
      </div>
      {children}
    </section>
  );
}

/** A panel group's facts, one a row: its word in the third ink, what it says beside it. */
export function FactRows({ rows }: { rows: readonly Fact[] }) {
  return (
    <dl className={PANEL_BOX}>
      {rows.map(([, term, value]) => (
        <div key={term} className="grid grid-cols-[104px_minmax(0,1fr)] gap-3 px-4 py-3">
          <dt className="text-meta text-ink-3">{term}</dt>
          <dd className="m-0 min-w-0 text-meta text-ink [overflow-wrap:anywhere]">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/** What went wrong, said where the user is looking. */
export function Problem({ text }: { text: string | null }) {
  return text ? (
    <p role="alert" className="m-0 text-meta text-deny">
      {text}
    </p>
  ) : null;
}

/** A panel group's box: rows inside one hairline edge, a hairline between each. */
export const PANEL_BOX =
  "m-0 flex list-none flex-col rounded-paper p-0 shadow-edge [&>*+*]:border-t [&>*+*]:border-hair-2";

/** One fact: its mark, its word, and what it says. */
export type Fact = readonly [icon: IconName, term: string, value: ReactNode];

/** The mark a connector wears on its tile, its card and its drawer: its vendor's logo drawn in
 * ink (brand v5: the page's only colours are its dots), else the set's glyph for what it is (an
 * app on this Mac), else its name's first letter, each on the same grey square. */
export function ConnectorMark({
  c,
  large = false,
  small = false,
}: {
  c: Pick<Connector, "id" | "connector" | "monogram" | "glyph">;
  large?: boolean;
  /** In a line of text, such as a chat's Connect card. */
  small?: boolean;
}) {
  const logo = logoOf(c.connector ?? c.id);
  const size = large
    ? "size-11 rounded-inset text-title"
    : small
      ? "size-7 rounded-[6px] text-meta"
      : "size-9 rounded-inset text-body";
  const square = cn(size, "grid flex-none place-items-center bg-paper text-ink-2");
  if (logo) {
    return (
      <span className={square}>
        <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" className="size-[50%]">
          <path d={logo.d} />
        </svg>
      </span>
    );
  }
  // A glyph says what the app is, so it wears the logo's square and ink.
  if (c.glyph) {
    return (
      <span aria-hidden="true" className={square}>
        {/* About half its box, as a logo is drawn. */}
        <Icon name={c.glyph} size={large ? "l" : small ? "s" : "m"} />
      </span>
    );
  }
  // No logo: the name's first letter, one letter so two names never collide on a guessed pair.
  return (
    <span aria-hidden="true" data-letter-mark="" className={cn(square, "font-bold")}>
      {c.monogram.slice(0, 1).toUpperCase()}
    </span>
  );
}

/** Facts with the mark of what each is (old Atlas `.kv` with its icons). */
export function Kv({ rows }: { rows: readonly Fact[] }) {
  return (
    <dl className="m-0 grid grid-cols-[120px_minmax(0,1fr)] gap-y-2 text-meta">
      {rows.map(([icon, term, value]) => (
        <Fragment key={term}>
          <dt className="flex items-center gap-1.5 text-ink-3">
            <Icon name={icon} size="xs" /> {term}
          </dt>
          <dd className="m-0 min-w-0 [overflow-wrap:anywhere]">{value}</dd>
        </Fragment>
      ))}
    </dl>
  );
}

/** What the search finds on a tab: "2 tools to add match “hub”, across every kind." */
export function MatchLine({
  count,
  one,
  many,
  find,
  end,
}: {
  count: number;
  one: string;
  many: string;
  find: string;
  end: string;
}) {
  return (
    <p className="m-0 text-meta text-ink-3">
      {count} {count === 1 ? one : many} “{find.trim()}”{end}
    </p>
  );
}

/** The last sign-in that didn't connect, in the provider's words, and the link to pass to the
 * company's IT admin when they must approve Atlas first. */
export function SignInProblemNote({ problem }: { problem: SignInProblem }) {
  const [copied, setCopied] = useState(false);
  const link = problem.adminLink;
  return (
    <div
      role="alert"
      className="flex flex-col gap-2 rounded-inset bg-paper-2 p-3 text-meta shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      <p className="m-0 flex items-start gap-1.5">
        <Icon name="info" size="xs" className="mt-[3px] flex-none" /> {problem.text}
      </p>
      {link && (
        <div className="flex items-center gap-2">
          <code
            aria-label="Link for your IT admin"
            className="min-w-0 flex-1 truncate font-mono text-faint text-ink-2"
          >
            {link}
          </code>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              void navigator.clipboard?.writeText(link);
              setCopied(true);
            }}
          >
            <Icon name="copy" size="xs" />
            {copied ? "Copied" : "Copy link"}
          </Button>
        </div>
      )}
    </div>
  );
}
