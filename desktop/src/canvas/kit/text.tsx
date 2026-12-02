// Page and text blocks: the page itself, sections, text, callouts, quotes, a divider, a table of
// contents and a status.
import { useState, type ReactNode } from "react";
import { placed } from "./place";

export type PageWidth = "column" | "wide" | "full";
export type Tone = "success" | "warning" | "danger";
export type CalloutTone = "info" | Tone;
export type StatusTone = "success" | "warning" | "danger" | "accent" | "neutral";

export interface PageProps {
  title: string;
  summary?: string;
  sources?: string[];
  /** One width for the whole Canvas: `column` reads as prose, `wide` holds a dashboard. */
  width?: PageWidth;
  children?: ReactNode;
}

export function Page(props: PageProps): ReactNode {
  return (
    <main className="ac-page" data-width={props.width ?? "column"} {...placed(props)}>
      <header>
        <h1 className="ac-title">{props.title}</h1>
        {props.summary && <p className="ac-summary">{props.summary}</p>}
        {props.sources && props.sources.length > 0 && (
          <p className="ac-sources">Sources: {props.sources.join(", ")}</p>
        )}
      </header>
      {props.children}
    </main>
  );
}

export interface SectionProps {
  heading?: string;
  id?: string;
  caption?: string;
  actions?: ReactNode;
  collapsible?: boolean;
  defaultOpen?: boolean;
  children?: ReactNode;
}

export function Section(props: SectionProps): ReactNode {
  const [open, setOpen] = useState(props.defaultOpen ?? true);
  const shown = !props.collapsible || open;
  return (
    <section className="ac-section" id={props.id} {...placed(props)}>
      {(props.heading || props.actions || props.collapsible) && (
        <div className="ac-section-head">
          {props.heading && <h2 className="ac-heading">{props.heading}</h2>}
          {props.actions}
          {props.collapsible && (
            <button className="ac-collapse" aria-expanded={open} onClick={() => setOpen(!open)}>
              {open ? "Hide" : "Show"}
            </button>
          )}
        </div>
      )}
      {props.caption && <div className="ac-caption">{props.caption}</div>}
      {shown && props.children}
    </section>
  );
}

export function Text(props: { children?: ReactNode }): ReactNode {
  return (
    <p className="ac-text" {...placed(props)}>
      {props.children}
    </p>
  );
}

export function Callout(props: {
  lead?: string;
  tone?: CalloutTone;
  children?: ReactNode;
}): ReactNode {
  return (
    <div className="ac-callout" data-tone={props.tone} role="note" {...placed(props)}>
      {props.lead && <span className="ac-lead">{props.lead}</span>}
      {props.children}
    </div>
  );
}

export function Quote(props: { children?: ReactNode; cite?: string }): ReactNode {
  return (
    <blockquote className="ac-quote" {...placed(props)}>
      {props.children}
      {props.cite && <cite className="ac-cite">{props.cite}</cite>}
    </blockquote>
  );
}

export function Divider(props: object): ReactNode {
  return <hr className="ac-divider" {...placed(props)} />;
}

export interface TableOfContentsItem {
  label: string;
  id?: string;
  depth?: number;
}

export function TableOfContents(props: {
  items: TableOfContentsItem[];
  title?: string;
}): ReactNode {
  return (
    <nav aria-label={props.title ?? "Contents"} {...placed(props)}>
      {props.title && <div className="ac-caption">{props.title}</div>}
      <ul className="ac-toc">
        {props.items.map((item, index) => (
          <li key={index} style={{ paddingLeft: (item.depth ?? 0) * 16 }}>
            {item.id ? <a href={`#${item.id}`}>{item.label}</a> : item.label}
          </li>
        ))}
      </ul>
    </nav>
  );
}

export function Status(props: { tone?: StatusTone; children: ReactNode }): ReactNode {
  return (
    <span className="ac-status" data-tone={props.tone ?? "neutral"} {...placed(props)}>
      {props.children}
    </span>
  );
}
