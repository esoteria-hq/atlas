// What the Connectors page and its windows share: a connector's mark, its facts, an app's tile and
// the grid.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/ConnectorsMarks.tsx and
// ConnectorsSheet.tsx `Kv`.
import { Fragment, type ReactNode, useId, useState } from "react";
import { type Connector, connectorId, type ConnectorSignInProblem } from "../../api/connectors";
import { Icon, type IconName } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { iconOf, logoOf } from "./connector-logos";
import type { ConnectionStatus } from "./connector-words";
import { cn } from "../../lib/utils";
import { actsOnReturn } from "../../components/fresh-press-guard";

export const OFFLINE = "Atlas hasn't answered yet. Connect when it's back.";

export const CATALOG_GRID =
  "grid grid-cols-1 gap-3 @min-[560px]:grid-cols-2 @min-[900px]:grid-cols-3";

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
      className={cn(
        "flex min-w-0 flex-col gap-2 rounded-paper px-3.5 py-3 shadow-line transition-colors duration-150 ease-paper motion-reduce:transition-none",
        live && "cursor-pointer hover:bg-paper",
      )}
    >
      <span className="flex min-w-0 items-center gap-3">
        {mark}
        <b
          className={cn(
            "min-w-0 flex-1 truncate text-body font-medium",
            locked ? "font-medium text-ink-2" : "text-ink",
          )}
        >
          {name}
        </b>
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
      </span>
      <span id={described} title={line} className="text-faint text-ink-3">
        {line}
      </span>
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
      className={cn(
        "inline-flex min-w-0 items-center gap-1.5",
        lost ? "text-warn" : setup ? "text-ink-2" : "text-ink-3",
        className,
      )}
    >
      {status.health !== "ok" && (
        <span
          aria-hidden="true"
          className={cn("size-1.5 flex-none rounded-full", lost ? "bg-warn" : "bg-ink")}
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
  "m-0 flex list-none flex-col rounded-paper p-0 shadow-edge [&>*+*]:border-t [&>*+*]:border-hair-2";

export type Fact = readonly [icon: IconName, term: string, value: ReactNode];

export function ConnectorMark({
  c,
  large = false,
  small = false,
}: {
  c: Pick<Connector, "id" | "monogram" | "identity" | "copy">;
  large?: boolean;
  small?: boolean;
}) {
  const key = connectorId(c);
  const logo = logoOf(key);
  const icon = logo ? undefined : iconOf(key);
  const size = large
    ? "size-11 rounded-inset text-title"
    : small
      ? "size-7 rounded-[6px] text-meta"
      : "size-9 rounded-inset text-body";
  const square = cn(size, "grid flex-none place-items-center bg-paper text-ink-2");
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
          className="size-[52%]"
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
        <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" className="size-[50%]">
          <path d={logo.d} />
        </svg>
      </span>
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
          className="size-[62%] object-contain"
        />
      </span>
    );
  }
  if (c.copy?.glyph) {
    return (
      <span aria-hidden="true" className={square}>
        <Icon name={c.copy.glyph} size={large ? "l" : small ? "s" : "m"} />
      </span>
    );
  }
  return (
    <span aria-hidden="true" data-letter-mark="" className={cn(square, "font-bold")}>
      {c.monogram.slice(0, 1).toUpperCase()}
    </span>
  );
}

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
