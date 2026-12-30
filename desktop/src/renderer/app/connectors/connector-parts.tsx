// What the Connectors page and its windows share: a connector's mark, its facts and an app's tile.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/ConnectorsMarks.tsx and
// ConnectorsSheet.tsx `Kv`.
import { type CSSProperties, Fragment, type ReactNode, useId, useState } from "react";
import { type Connector, connectorId, type ConnectorSignInProblem } from "../../api/connectors";
import "../../components/card-ink.css";
import { Icon, type IconName } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { iconOf, logoOf } from "./connector-logos";
import { oneLine } from "./one-line";
import type { ConnectionStatus } from "./connector-words";
import type { Light } from "../../lib/lights";
import { cn } from "../../lib/utils";
import { actsOnReturn } from "../../components/fresh-press-guard";

export const OFFLINE = "Atlas hasn't answered yet. Connect when it's back.";

const ROW =
  "group flex min-w-0 w-[272px] items-center gap-3 rounded-paper px-2.5 transition-colors duration-150 ease-paper motion-reduce:transition-none";
const CARD = "leaf lane-leaf group relative flex w-[236px] min-w-0 rounded-paper-2 p-4";

/** Where a tile stands on the lane: its key among the things there, the ink of its kind, and
 * whether it is a card or a row. */
export interface Place {
  key: string;
  light: Light;
  card: boolean;
}

export interface TileConnect {
  label: string;
  onClick: () => void;
  disabled?: boolean;
  title?: string;
}

export function AppTile({
  name,
  mark,
  line,
  locked,
  problem = false,
  connected = false,
  place,
  connect,
}: {
  name: string;
  mark: ReactNode;
  line: string;
  locked: boolean;
  /** `line` says what went wrong: said whole, never cut to a thought. */
  problem?: boolean;
  /** It connected while the page is open: its key says so and opens it. */
  connected?: boolean;
  place?: Place;
  connect: TileConnect | null;
}) {
  const described = useId();
  const live = connect !== null && !connect.disabled;
  const whole = locked || problem;
  const thought = oneLine(line);
  const said = whole || thought.length >= line.trim().length - 1 ? line : thought;
  const press = () => {
    if (live) connect.onClick();
  };
  const card = place?.card ?? false;
  return (
    <article
      aria-label={connected ? `${name}, connected` : name}
      aria-describedby={described}
      tabIndex={-1}
      data-roving=""
      data-app-tile=""
      data-place={place?.key}
      data-walk-item={place?.light}
      data-unpiled={card ? undefined : ""}
      data-light={card ? place?.light : undefined}
      data-roving-words={name}
      {...actsOnReturn}
      onKeyDown={(event) => {
        if (event.key !== "Enter" || event.target !== event.currentTarget) return;
        event.preventDefault();
        press();
      }}
      onClick={(event) => {
        if (event.target instanceof Element && event.target.closest("button")) return;
        press();
      }}
      className={cn(card ? CARD : ROW, live && !card && "[@media(hover:hover)]:hover:bg-paper")}
    >
      <span
        data-card-words={card ? "" : undefined}
        className={cn(
          "relative flex min-w-0 flex-1",
          card ? "flex-col items-start justify-between gap-3" : "items-center gap-3",
        )}
      >
        {mark}
        <span className={cn("flex min-w-0 flex-col", card ? "w-full" : "flex-1")}>
          <b
            className={cn(
              "truncate font-medium",
              card ? "text-title leading-[1.25]" : "text-body",
              locked ? "text-ink-2" : "text-ink",
            )}
          >
            {name}
          </b>
          <span
            id={said === line ? described : undefined}
            title={line}
            className={cn(
              "text-ink-3",
              card ? "text-meta" : "text-faint",
              whole || card ? "line-clamp-2" : "truncate",
            )}
          >
            {said}
          </span>
        </span>
      </span>
      {said !== line && (
        <span id={described} hidden>
          {line}
        </span>
      )}
      {connect && (
        <Button
          size="icon-sm"
          variant="quiet"
          className={cn("flex-none", card && "absolute! top-4 right-4")}
          disabled={connect.disabled}
          title={connect.title ?? "Connect"}
          aria-label={connect.label}
          onClick={connect.onClick}
        >
          <Icon name={connected ? "check" : "plus"} size="xs" />
        </Button>
      )}
    </article>
  );
}

export function StatusWords({
  status,
  className,
}: {
  status: ConnectionStatus;
  className?: string;
}) {
  const lost = status.health === "lost";
  const setup = status.health === "setup";
  return (
    <span
      data-light={lost ? "amber" : undefined}
      className={cn(
        "inline-flex min-w-0 items-center gap-1.5",
        lost ? "text-(--lit-ink)" : setup ? "text-ink-2" : "text-ink-3",
        className,
      )}
    >
      {status.health !== "ok" && (
        <span
          aria-hidden="true"
          className={cn("size-1.5 flex-none rounded-full", lost ? "bg-(--light-dot)" : "bg-ink")}
        />
      )}
      <span title={status.title ?? status.words} className="truncate">
        {status.words}
      </span>
    </span>
  );
}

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

export function Problem({ text }: { text: string | null }) {
  return text ? (
    <p role="alert" className="m-0 text-meta text-deny">
      {text}
    </p>
  ) : null;
}

export const PANEL_BOX =
  "m-0 flex list-none flex-col rounded-paper-2 bg-paper-2 p-0 shadow-(--shadow-card) [&>*+*]:border-t [&>*+*]:border-hair-2";

export type Fact = readonly [icon: IconName, term: string, value: ReactNode];

export function ConnectorMark({
  c,
  large = false,
  small = false,
  size: sized,
}: {
  c: Pick<Connector, "id" | "monogram" | "identity" | "copy">;
  large?: boolean;
  small?: boolean;
  /** `xl`: a connected app, leading its card. `s`: a row of Settings. `bare`: the logo
   * alone, in a line of them; `row`: the size of a row's icon. */
  size?: "bare" | "row" | "s" | "xl";
}) {
  const key = connectorId(c);
  const logo = logoOf(key);
  const icon = logo ? undefined : iconOf(key);
  const size =
    sized === "xl"
      ? "size-14 rounded-[14px] text-title"
      : sized === "bare"
        ? "size-4 text-faint"
        : sized === "row"
          ? "size-[18px] text-faint"
          : sized === "s"
            ? "size-8 rounded-inset text-meta"
            : large
              ? "size-11 rounded-inset text-title"
              : small
                ? "size-7 rounded-[6px] text-meta"
                : "size-10 rounded-inset text-title";
  const square = cn(
    "relative grid flex-none place-items-center",
    sized === "bare" || sized === "row" ? "[&>*]:size-full!" : "plate text-ink",
    size,
  );
  if (key === "onepassword") {
    // Original geometric shield-and-keyhole SVG for 1Password (no third-party icon assets).
    return (
      <span className={square} data-onepassword-mark="">
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.75"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
          className="relative size-[52%]"
        >
          <path d="M12 2.5 4.5 5.5v6c0 4.8 3.2 8.9 7.5 10 4.3-1.1 7.5-5.2 7.5-10v-6L12 2.5z" />
          <circle cx="12" cy="10.2" r="2.2" />
          <path d="M12 12.4v4.1" />
        </svg>
      </span>
    );
  }
  if (logo) {
    return (
      <span className={square}>
        <svg
          viewBox="0 0 24 24"
          fill="currentColor"
          aria-hidden="true"
          className="relative size-[50%]"
        >
          <path d={logo.d} />
        </svg>
      </span>
    );
  }
  if (icon && sized === "row") {
    // One of a list in one ink: the logo's own shape, in that ink.
    const drawn: CSSProperties & Record<`--${string}`, string> = { "--logo": `url("${icon}")` };
    return (
      <span aria-hidden="true" data-brand-icon="" className={cn("card-logo", size)} style={drawn} />
    );
  }
  if (icon) {
    return (
      <span className={square}>
        <img
          src={icon}
          alt=""
          aria-hidden="true"
          data-brand-icon=""
          className="relative size-[62%] rounded-[4px] object-contain [[data-theme=dark]_&]:invert"
        />
      </span>
    );
  }
  if (c.copy?.glyph) {
    return (
      <span aria-hidden="true" className={square}>
        <Icon
          name={c.copy.glyph}
          size={large || sized === "xl" ? "l" : small || sized === "bare" ? "s" : "m"}
          className="relative"
        />
      </span>
    );
  }
  return (
    <span aria-hidden="true" data-letter-mark="" className={cn(square, "font-medium")}>
      <span className="relative">{c.monogram.slice(0, 1).toUpperCase()}</span>
    </span>
  );
}

export function Kv({ rows }: { rows: readonly Fact[] }) {
  return (
    <dl className="m-0 grid grid-cols-[128px_minmax(0,1fr)] gap-y-3 text-meta">
      {rows.map(([icon, term, value]) => (
        <Fragment key={term}>
          <dt className="flex items-center gap-3 text-ink-3">
            <Icon name={icon} className="flex-none text-ink-2" /> {term}
          </dt>
          <dd className="m-0 min-w-0 self-center [overflow-wrap:anywhere]">{value}</dd>
        </Fragment>
      ))}
    </dl>
  );
}

export function SignInProblemNote({ problem }: { problem: ConnectorSignInProblem }) {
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
